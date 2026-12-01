#!/usr/bin/env python3
"""./pr --check <PR URL>: check open review comments on a pull request.

For every comment that still needs an answer, Claude decides whether it is
valid. Valid comments get a code change (with a test where one makes sense);
invalid ones (wrong premise, or the change would cause a regression) get a
clear reply explaining why. The repo's checks run after the changes, and
nothing is committed, pushed or posted until the developer says yes.

Called by ./pr; run `./pr --help` for the options. Python 3.9, stdlib only.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS = ("pca-backend-v2", "pca-frontend-v2")
MAX_DIFF_BYTES = 150_000
MAX_FIX_ATTEMPTS = 2
MARKER = "pr-check"  # hidden marker in replies, so a comment isn't answered twice

YELLOW, RED, GREEN, DIM, BOLD, RESET = (
    ("\033[33m", "\033[31m", "\033[32m", "\033[2m", "\033[1m", "\033[0m")
    if sys.stdout.isatty() else ("",) * 6
)

# Checks the script runs itself after Claude's changes (mirrors CI, minus infra).
CHECKS = {
    "pca-backend-v2": [
        ("lint", ["npm", "run", "lint"]),
        ("format", ["npm", "run", "format:check"]),
        ("build", ["npm", "run", "build"]),
        ("unit tests", ["npm", "test", "--", "--runInBand"]),
    ],
    "pca-frontend-v2": [
        ("lint", ["npm", "run", "lint"]),
        ("typecheck", ["npm", "run", "typecheck"]),
        ("unit tests", ["npm", "test"]),
    ],
}
FULL_CHECKS = {
    "pca-backend-v2": [
        ("database tests", ["npm", "run", "test:database"]),
        ("e2e tests", ["npm", "run", "test:e2e"]),
    ],
    "pca-frontend-v2": [
        ("unused code", ["npm", "run", "lint:unused"]),
        ("build", ["npm", "run", "build"]),
    ],
}

# Bash commands the headless Claude may run. Anything else is denied.
READ_TOOLS = [
    "Read", "Grep", "Glob",
    "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)",
    "Bash(git status:*)", "Bash(git blame:*)", "Bash(git grep:*)", "Bash(ls:*)",
]
TEST_TOOLS = [
    "Bash(npm test:*)", "Bash(npm run test:*)", "Bash(npm run lint:*)",
    "Bash(npm run typecheck:*)", "Bash(npm run build:*)", "Bash(npm run format:*)",
    "Bash(npm run prisma:generate:*)", "Bash(npm run prisma:validate:*)",
    "Bash(npx jest:*)", "Bash(npx vitest:*)", "Bash(npx tsc:*)",
    "Bash(npx prettier:*)", "Bash(npx eslint:*)",
]
EDIT_TOOLS = ["Edit", "Write", "MultiEdit"]
NEVER_TOOLS = [
    "Bash(git commit:*)", "Bash(git push:*)", "Bash(git reset:*)", "Bash(git checkout:*)",
    "Bash(git stash:*)", "Bash(gh:*)", "Bash(npm run db:*)", "Bash(npm run prisma:migrate:*)",
    "Bash(npm run prisma:deploy:*)", "WebFetch", "WebSearch",
]

VERDICTS = ["valid", "partially_valid", "invalid", "already_addressed", "needs_discussion"]
VERDICT_LABEL = {
    "valid": GREEN + "VALID" + RESET,
    "partially_valid": YELLOW + "PARTLY VALID" + RESET,
    "invalid": RED + "NOT VALID" + RESET,
    "already_addressed": DIM + "ALREADY ADDRESSED" + RESET,
    "needs_discussion": YELLOW + "NEEDS DISCUSSION" + RESET,
}

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "comments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "verdict": {"type": "string", "enum": VERDICTS},
                    "summary": {"type": "string"},
                    "reply": {"type": "string"},
                    "files_changed": {"type": "array", "items": {"type": "string"}},
                    "tests": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["key", "verdict", "summary", "reply", "files_changed", "tests"],
            },
        },
        "commit_message": {"type": "string"},
        "notes": {"type": "string"},
    },
    "required": ["comments", "commit_message", "notes"],
}


def info(msg):
    print(f"{YELLOW}[pr]{RESET} {msg}", flush=True)


def warn(msg):
    print(f"{RED}[pr]{RESET} {msg}", file=sys.stderr, flush=True)


def die(msg):
    warn(msg)
    sys.exit(1)


def run(cmd, cwd=None, check=True, input=None):
    """Run a command and return stdout. Raises with stderr on failure when check."""
    p = subprocess.run(cmd, cwd=cwd, input=input, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed:\n{p.stderr.strip() or p.stdout.strip()}")
    return p.stdout


def gh_json(args, cwd=None, input=None):
    return json.loads(run(["gh", *args], cwd=cwd, input=input) or "null")


def ask(prompt, choices):
    """Ask on the terminal; returns the first letter chosen. Defaults to 'n' without a tty."""
    try:
        with open("/dev/tty", "r+") as tty:
            while True:
                tty.write(prompt)
                tty.flush()
                answer = tty.readline().strip().lower()[:1]
                if answer in choices:
                    return answer
    except OSError:
        return "n"


# ── Pull request and comments ────────────────────────────────────────────────

def parse_url(url):
    m = re.match(r"^(?:https?://)?github\.com/([^/]+)/([^/]+)/pull/(\d+)", url.strip())
    if not m:
        die(f"Not a pull request link: {url}\n     Expected https://github.com/<owner>/<repo>/pull/<number>")
    owner, repo, number = m.group(1), m.group(2), int(m.group(3))
    if repo not in REPOS:
        die(f"{repo} isn't in this workspace (expected one of: {', '.join(REPOS)}).")
    return owner, repo, number


THREADS_QUERY = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      reviewThreads(first: 100) {
        nodes {
          id isResolved isOutdated path line originalLine
          comments(first: 50) {
            nodes { databaseId body url createdAt diffHunk author { login __typename } }
          }
        }
      }
    }
  }
}
"""


def fetch_pending(owner, repo, number, me, cwd):
    """Comments that still need an answer, each with a short key (T1, R1, C1)."""
    data = gh_json(["api", "graphql", "-f", f"query={THREADS_QUERY}",
                    "-f", f"owner={owner}", "-f", f"repo={repo}", "-F", f"number={number}"], cwd)
    threads = data["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    reviews = gh_json(["api", "--paginate", "--slurp", f"repos/{owner}/{repo}/pulls/{number}/reviews"], cwd)
    issue_comments = gh_json(["api", "--paginate", "--slurp", f"repos/{owner}/{repo}/issues/{number}/comments"], cwd)
    reviews = [r for page in reviews for r in page]
    issue_comments = [c for page in issue_comments for c in page]

    answered = set()
    for c in issue_comments:
        answered.update(re.findall(rf"<!-- {MARKER}:(\w+:\d+) -->", c.get("body") or ""))

    pending = []
    for t in threads:
        comments = t["comments"]["nodes"]
        if t["isResolved"] or not comments:
            continue
        last = comments[-1]
        if (last["author"] or {}).get("login") == me:
            continue  # we spoke last; waiting on the reviewer
        first = comments[0]
        pending.append({
            "key": f"T{len([p for p in pending if p['kind'] == 'thread']) + 1}",
            "kind": "thread",
            "reply_to": first["databaseId"],
            "author": (first["author"] or {}).get("login", "ghost"),
            "url": first["url"],
            "path": t["path"],
            "line": t["line"] or t["originalLine"],
            "outdated": t["isOutdated"],
            "diff_hunk": first.get("diffHunk") or "",
            "conversation": [
                {"author": (c["author"] or {}).get("login", "ghost"), "body": c["body"]}
                for c in comments
            ],
        })

    for r in reviews:
        login = (r.get("user") or {}).get("login", "ghost")
        body = (r.get("body") or "").strip()
        if not body or login == me or f"review:{r['id']}" in answered:
            continue
        pending.append({
            "key": f"R{len([p for p in pending if p['kind'] == 'review']) + 1}",
            "kind": "review",
            "reply_to": r["id"],
            "author": login,
            "url": r.get("html_url", ""),
            "state": r.get("state", ""),
            "conversation": [{"author": login, "body": body}],
        })

    for c in issue_comments:
        user = c.get("user") or {}
        login = user.get("login", "ghost")
        body = (c.get("body") or "").strip()
        # Bot top-level comments are deploy previews, coverage and the like; skip them.
        if not body or login == me or user.get("type") == "Bot" or f"comment:{c['id']}" in answered:
            continue
        if f"<!-- {MARKER}:" in body:
            continue
        pending.append({
            "key": f"C{len([p for p in pending if p['kind'] == 'comment']) + 1}",
            "kind": "comment",
            "reply_to": c["id"],
            "author": login,
            "url": c.get("html_url", ""),
            "conversation": [{"author": login, "body": body}],
        })
    return pending


def describe(item):
    if item["kind"] == "thread":
        where = f"{item['path']}:{item['line']}" + (" (outdated)" if item["outdated"] else "")
        return f"inline comment on {where}"
    if item["kind"] == "review":
        state = item.get("state", "").replace("_", " ").lower()
        return f"review ({state})" if state else "review"
    return "PR comment"


# ── Local repo ───────────────────────────────────────────────────────────────

def git(dir, *args, check=True):
    return run(["git", "-C", dir, *args], check=check).strip()


def dirty(dir):
    return git(dir, "status", "--porcelain")


def prepare_branch(dir, pr, number):
    """Get the PR's head branch checked out and up to date."""
    head = pr["headRefName"]
    branch = git(dir, "rev-parse", "--abbrev-ref", "HEAD")
    if dirty(dir):
        die(f"{os.path.basename(dir)} has uncommitted changes. Commit or stash them first:\n"
            + textwrap.indent(dirty(dir), "     "))
    if branch != head:
        info(f"Switching {os.path.basename(dir)} from {branch} to {head}")
        run(["gh", "pr", "checkout", str(number)], cwd=dir)
    git(dir, "fetch", "--quiet", "origin", head, pr["baseRefName"])
    behind = git(dir, "rev-list", "--count", f"HEAD..origin/{head}")
    if behind != "0":
        info(f"Pulling {behind} new commit(s) from origin/{head}")
        git(dir, "merge", "--ff-only", f"origin/{head}")
    ahead = git(dir, "rev-list", "--count", f"origin/{head}..HEAD")
    if ahead != "0":
        info(f"Note: {ahead} local commit(s) on {head} aren't pushed yet; they'll be pushed with the fix.")


def changed_files(dir):
    out = git(dir, "status", "--porcelain", "--untracked-files=all")
    files = []
    for line in out.splitlines():
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        files.append(path.strip('"'))
    return files


# ── Claude ───────────────────────────────────────────────────────────────────

def build_context(repo, pr, pending, dir, tmp):
    diff = git(dir, "diff", f"origin/{pr['baseRefName']}...HEAD", "--",
               ".", ":(exclude)package-lock.json", ":(exclude)*.snap")
    if len(diff) > MAX_DIFF_BYTES:
        diff = diff[:MAX_DIFF_BYTES] + "\n… (diff truncated; read the files directly)"
    parts = [
        f"Repository: {repo}",
        f"Pull request #{pr['number']}: {pr['title']}",
        f"Branch: {pr['headRefName']} -> {pr['baseRefName']}",
        f"PR author: {pr['author']['login']}",
        "",
        "=== PR description ===",
        pr.get("body") or "(empty)",
        "",
        "=== Review comments to check ===",
    ]
    for item in pending:
        parts.append(f"\n--- [{item['key']}] {describe(item)} by @{item['author']} ({item['url']})")
        if item["kind"] == "thread":
            parts.append("Code it's attached to:\n```diff\n" + item["diff_hunk"] + "\n```")
        for c in item["conversation"]:
            parts.append(f"@{c['author']}:\n{c['body']}\n")
    parts += ["", f"=== PR diff (git diff origin/{pr['baseRefName']}...HEAD) ===", diff]
    path = os.path.join(tmp, "context.md")
    with open(path, "w") as f:
        f.write("\n".join(parts))
    return path


def instructions(repo, analyse_only, keys):
    do_changes = (
        "This is a dry run: do NOT edit any files. Still investigate fully, and write the "
        "replies as if the valid changes were made, describing the change you would make."
        if analyse_only else
        "For valid (or partly valid) comments, make the change in this repository:\n"
        "- Make the smallest change that fully satisfies the comment. Follow the patterns "
        "already used nearby. Don't refactor or touch unrelated code.\n"
        "- Add or update a test that would fail without the fix. If the reviewer asks for a "
        "specific test, write that test.\n"
        "- Run the tests for the code you touched, plus the type check, and make them pass. "
        "Format changed files with prettier if the repo uses it.\n"
        "- Never commit, push, switch branches or post anything; the script does that after "
        "the developer approves."
    )
    return textwrap.dedent(f"""\
        You are helping the author of a pull request in {repo} deal with open review
        comments. The PR, the comments (keys {', '.join(keys)}) and the diff are on stdin.
        You are in the repository with the PR branch checked out.

        For each comment, read the code it refers to (and its callers and tests) before
        deciding. Then pick one verdict:
        - valid: the reviewer is right and the change is safe.
        - partially_valid: part of it is right; change that part and explain the rest.
        - invalid: the premise is wrong, it is already handled elsewhere, or doing it would
          cause a regression (breaks existing behaviour, an API contract, data, other callers
          or tests). Say concretely what would break.
        - already_addressed: the current code already does what was asked, or the thread
          already has a reply that settles it. Use an empty reply if nothing more needs saying.
        - needs_discussion: it is a product or design decision the author must make, or the
          comment is unclear. The reply asks one specific question.
        Judge on the code, not on who wrote the comment. Don't agree just to be agreeable,
        and don't argue just to avoid work.

        {do_changes}

        Writing the reply (it is posted on GitHub as the PR author, to the reviewer):
        - Open with the answer in one sentence ("Good catch, fixed." / "I'd keep this as
          is, because ...").
        - Then explain in plain words, short paragraphs or a short list. Someone who hasn't
          read the code closely should still follow it.
        - Be specific: name files and functions, and for "invalid" give a concrete example
          of what would go wrong (inputs, steps, result). Offer an alternative if there is one.
        - For changes: say what changed, where, and which test covers it. Don't mention the
          commit; the script adds the commit link.
        - Friendly and direct. No emojis, no filler, no repeating the comment back.
          Usually 60-200 words; longer only when the reasoning needs it.

        Return, for every key: the verdict, a one-line summary for the terminal, the reply,
        files_changed (paths you changed for this comment; empty if none) and tests (test
        files you added or changed, or test commands you ran, for this comment). Also a
        commit_message for all changes in this repo's style (see git log, e.g.
        "PRP-123 | fix(api): ..."), and notes for the developer (risks, anything you
        couldn't verify, follow-ups; empty if none).""")


def claude(prompt, cwd, tools, stdin_path=None, resume=None, log_path=None):
    """Run headless Claude, showing its tool use as it goes. Returns (result, session_id)."""
    cmd = [
        "claude", "-p", prompt,
        "--output-format", "stream-json", "--verbose",
        "--json-schema", json.dumps(RESULT_SCHEMA),
        "--allowedTools", *tools,
        "--disallowedTools", *NEVER_TOOLS,
        "--permission-mode", "acceptEdits" if any(t in tools for t in EDIT_TOOLS) else "default",
    ]
    if resume:
        cmd += ["--resume", resume]
    stdin = open(stdin_path) if stdin_path else subprocess.DEVNULL
    log = open(log_path, "a") if log_path else None
    result, session = None, resume
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=stdin, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        for line in proc.stdout:
            if log:
                log.write(line)
            try:
                event = json.loads(line)
            except ValueError:
                continue
            session = event.get("session_id") or session
            if event.get("type") == "assistant":
                for block in event.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use" and block.get("name") != "StructuredOutput":
                        print(f"   {DIM}· {tool_line(block, cwd)}{RESET}", flush=True)
            elif event.get("type") == "result":
                if event.get("is_error") or not event.get("structured_output"):
                    raise RuntimeError(f"Claude stopped: {event.get('subtype')} {str(event.get('result'))[:300]}")
                result = event["structured_output"]
        proc.wait()
        if result is None:
            raise RuntimeError(f"Claude exited without a result: {proc.stderr.read()[:500]}")
    finally:
        if stdin_path:
            stdin.close()
        if log:
            log.close()
    return result, session


def tool_line(block, cwd):
    name, args = block.get("name", ""), block.get("input", {})
    detail = args.get("command") or args.get("file_path") or args.get("pattern") or ""
    detail = str(detail).replace(cwd + "/", "").splitlines()[0] if detail else ""
    return f"{name} {detail}"[:110]


# ── Checks ───────────────────────────────────────────────────────────────────

def docker_running():
    return shutil.which("docker") is not None and subprocess.run(
        ["docker", "info"], capture_output=True).returncode == 0


def plan_checks(repo, dir, files, full):
    checks = list(CHECKS[repo])
    if repo == "pca-backend-v2":
        if any(f.startswith("prisma/") for f in files):
            checks.insert(0, ("prisma generate", ["npm", "run", "prisma:generate"]))
        db_specs = [f for f in files if f.startswith("test/database/") and f.endswith(".spec.ts")]
        if db_specs and not full:
            checks.append((f"database tests ({len(db_specs)} changed file(s))",
                           ["npm", "run", "test:database", "--", "--runTestsByPath", *db_specs]))
    if full:
        checks += FULL_CHECKS[repo]
    return checks


def run_checks(dir, checks, log_path):
    """Run each check; returns list of (name, ok, output_tail, cmd)."""
    results = []
    needs_docker = None
    for name, cmd in checks:
        if "test:database" in cmd or "test:e2e" in cmd:
            if needs_docker is None:
                needs_docker = docker_running()
            if not needs_docker:
                print(f"   {YELLOW}–{RESET} {name}: skipped (Docker isn't running)")
                results.append((name, None, "Docker isn't running", cmd))
                continue
        print(f"   {DIM}… {name}{RESET}", end="\r", flush=True)
        p = subprocess.run(cmd, cwd=dir, capture_output=True, text=True)
        output = (p.stdout + p.stderr)
        with open(log_path, "a") as log:
            log.write(f"\n===== {name}: {' '.join(cmd)} (exit {p.returncode})\n{output}")
        ok = p.returncode == 0
        print(f"   {GREEN + '✓' if ok else RED + '✗'}{RESET} {name}" + " " * 20)
        results.append((name, ok, output[-6000:], cmd))
    return results


def fails_without_changes(dir, cmd):
    """Re-run a failing check with our changes stashed: True if it fails there too."""
    git(dir, "stash", "push", "--include-untracked", "--quiet", "-m", "pr-check baseline")
    try:
        return subprocess.run(cmd, cwd=dir, capture_output=True).returncode != 0
    finally:
        git(dir, "stash", "pop", "--quiet")


# ── Replies ──────────────────────────────────────────────────────────────────

def post_reply(item, body, owner, repo, number, cwd):
    if item["kind"] == "thread":
        path = f"repos/{owner}/{repo}/pulls/{number}/comments/{item['reply_to']}/replies"
        body = f"{body}\n\n<!-- {MARKER}:thread:{item['reply_to']} -->"
    else:
        quote = item["conversation"][0]["body"].strip().splitlines()[0]
        quote = quote if len(quote) <= 160 else quote[:157] + "..."
        kind = "review" if item["kind"] == "review" else "comment"
        body = (f"@{item['author']} re: [your {kind}]({item['url']})\n> {quote}\n\n{body}"
                f"\n\n<!-- {MARKER}:{kind}:{item['reply_to']} -->")
        path = f"repos/{owner}/{repo}/issues/{number}/comments"
    out = gh_json(["api", "-X", "POST", path, "-F", "body=@-"], cwd, input=body)
    return out.get("html_url", "")


def edit_replies(replies, pending, tmp):
    """Open all replies in $EDITOR as one file; read them back."""
    path = os.path.join(tmp, "replies.md")
    with open(path, "w") as f:
        f.write("<!-- Edit the replies below. Empty a reply to skip posting it. "
                "Keep the ==== lines. -->\n\n")
        for item in pending:
            f.write(f"==== {item['key']} @{item['author']} {describe(item)}\n\n{replies.get(item['key'], '')}\n\n")
    subprocess.run([os.environ.get("EDITOR", "vi"), path], stdin=open("/dev/tty"), stdout=open("/dev/tty", "w"))
    text = open(path).read()
    text = re.sub(r"^<!-- Edit the replies below.*?-->\n", "", text, flags=re.S)
    edited = {}
    for m in re.finditer(r"^==== (\w+) [^\n]*\n(.*?)(?=^==== |\Z)", text, flags=re.S | re.M):
        edited[m.group(1)] = m.group(2).strip()
    return edited


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    args = sys.argv[1:]
    url, dry_run, yes, full = None, False, False, False
    for a in args:
        if a in ("--dry-run", "-n"):
            dry_run = True
        elif a in ("--yes", "-y"):
            yes = True
        elif a == "--full":
            full = True
        elif a.startswith("-"):
            die(f"Unknown option for --check: {a} (try ./pr --help)")
        elif url is None:
            url = a
        else:
            die(f"Unexpected argument: {a}")
    if not url:
        die("--check needs the pull request link, e.g. ./pr --check https://github.com/Entvas/pca-backend-v2/pull/210")

    for tool, hint in (("gh", "brew install gh"), ("claude", "npm i -g @anthropic-ai/claude-code")):
        if not shutil.which(tool):
            die(f"{tool} isn't installed ({hint}).")
    if subprocess.run(["gh", "auth", "status"], capture_output=True).returncode != 0:
        die("gh isn't signed in. Run: gh auth login")

    owner, repo, number = parse_url(url)
    dir = os.path.join(ROOT, repo)
    if not os.path.isdir(os.path.join(dir, ".git")):
        die(f"Missing {dir}")

    me = run(["gh", "api", "user", "--jq", ".login"]).strip()
    pr = gh_json(["pr", "view", str(number), "--repo", f"{owner}/{repo}", "--json",
                  "number,title,body,state,headRefName,baseRefName,author,isCrossRepository,url"])
    if pr["state"] != "OPEN":
        die(f"{pr['url']} is {pr['state'].lower()}; nothing to do.")
    if pr["isCrossRepository"]:
        die("This PR comes from a fork; --check only works on branches in the same repo.")

    print(f"{YELLOW}── {repo} #{number}{RESET} {pr['title']}")
    pending = fetch_pending(owner, repo, number, me, dir)
    if not pending:
        info("No open review comments need an answer (resolved threads, and threads where you replied last, are skipped).")
        return 0
    info(f"{len(pending)} comment(s) to check:")
    for item in pending:
        first = item["conversation"][-1]["body"].strip().splitlines()[0]
        print(f"   {BOLD}{item['key']}{RESET} @{item['author']}, {describe(item)}: {DIM}{first[:80]}{RESET}")

    prepare_branch(dir, pr, number)

    state_dir = os.path.join(ROOT, ".pr-check")
    os.makedirs(state_dir, exist_ok=True)
    log_path = os.path.join(state_dir, f"{repo}-{number}.log")
    open(log_path, "w").close()
    tmp = tempfile.mkdtemp(prefix="pr-check-")
    try:
        return check(owner, repo, number, pr, pending, dir, tmp, state_dir, log_path, dry_run, yes, full)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check(owner, repo, number, pr, pending, dir, tmp, state_dir, log_path, dry_run, yes, full):
    context = build_context(repo, pr, pending, dir, tmp)
    keys = [p["key"] for p in pending]
    tools = READ_TOOLS + ([] if dry_run else TEST_TOOLS + EDIT_TOOLS)
    info("Claude is reviewing the comments" + (" (dry run: no edits)" if dry_run else "") + "…")
    try:
        result, session = claude(instructions(repo, dry_run, keys), dir, tools,
                                 stdin_path=context, log_path=log_path)
    except RuntimeError as e:
        die(str(e))

    by_key = {c["key"]: c for c in result["comments"]}
    missing = [k for k in keys if k not in by_key]
    if missing:
        warn(f"Claude returned no verdict for {', '.join(missing)}; they won't get a reply.")

    files = [] if dry_run else changed_files(dir)
    if dry_run and changed_files(dir):
        warn("Files changed during a dry run; leaving them for you to inspect (git status).")

    # Verify: run the repo's checks ourselves; let Claude fix failures it caused.
    results, ok = [], True
    if files:
        attempt = 0
        while True:
            info(f"Running checks on {len(files)} changed file(s)…")
            results = run_checks(dir, plan_checks(repo, dir, files, full), log_path)
            failed = [r for r in results if r[1] is False]
            caused = []
            for name, _, output, cmd in failed:
                if fails_without_changes(dir, cmd):
                    print(f"   {DIM}  {name} also fails without these changes (not caused by them){RESET}")
                else:
                    caused.append((name, output))
            if not caused:
                break
            attempt += 1
            if attempt > MAX_FIX_ATTEMPTS:
                ok = False
                break
            info(f"{', '.join(n for n, _ in caused)} failed because of the changes; asking Claude to fix it (attempt {attempt}/{MAX_FIX_ATTEMPTS})…")
            failure_text = "\n\n".join(f"=== {n} ===\n{o}" for n, o in caused)
            path = os.path.join(tmp, "failures.txt")
            with open(path, "w") as f:
                f.write(failure_text)
            try:
                result, session = claude(
                    "These checks now fail because of your changes (output on stdin). Fix the "
                    "cause without weakening or skipping tests, re-run them, then return the full "
                    "result again for every comment, updating replies if the change is different now.",
                    dir, tools, stdin_path=path, resume=session, log_path=log_path)
            except RuntimeError as e:
                warn(str(e))
                ok = False
                break
            by_key = {c["key"]: c for c in result["comments"]}
            files = changed_files(dir)

    # Summary
    print()
    for item in pending:
        c = by_key.get(item["key"])
        if not c:
            continue
        print(f"{BOLD}{item['key']}{RESET} @{item['author']}, {describe(item)}")
        print(f"   {VERDICT_LABEL.get(c['verdict'], c['verdict'])}: {c['summary']}")
        if c["files_changed"]:
            label = "Would change" if dry_run else "Changed"
            print(f"   {DIM}{label}: {', '.join(c['files_changed'])}{RESET}")
        if c["reply"].strip():
            print(f"   {DIM}Reply:{RESET}")
            print(textwrap.indent(c["reply"].strip(), "   │ "))
        print()
    if result.get("notes", "").strip():
        print(f"{YELLOW}Notes from Claude:{RESET}\n" + textwrap.indent(result["notes"].strip(), "   "))
        print()
    if files:
        print(f"{DIM}" + git(dir, "diff", "--stat") + f"{RESET}")
        untracked = git(dir, "ls-files", "--others", "--exclude-standard")
        if untracked:
            print(f"{DIM} new: {', '.join(untracked.splitlines())}{RESET}")
        print()
    for k, c in by_key.items():
        if c["verdict"] in ("valid", "partially_valid") and not c["files_changed"] and not dry_run:
            warn(f"{k} is marked {c['verdict']} but no files were changed for it; check before posting.")

    replies = {k: c["reply"].strip() for k, c in by_key.items() if c["reply"].strip()}
    replies_path = os.path.join(state_dir, f"{repo}-{number}-replies.md")
    with open(replies_path, "w") as f:
        for item in pending:
            if item["key"] in replies:
                f.write(f"## {item['key']} @{item['author']} ({item['url']})\n\n{replies[item['key']]}\n\n")

    if dry_run:
        info(f"Dry run: nothing changed, committed or posted. Draft replies: {replies_path}")
        return 0
    if not ok:
        warn("Checks still fail after the changes, so nothing was committed or posted.")
        warn(f"The changes are left in {repo} for you to look at. Check output: {log_path}")
        warn(f"Draft replies: {replies_path}")
        return 1
    skipped = [r[0] for r in results if r[1] is None]
    if skipped:
        warn(f"Not run: {', '.join(skipped)}. Start Docker and re-run, or run them yourself before pushing.")
    if not replies and not files:
        info("Nothing to change and nothing to reply.")
        return 0

    # Confirm before anything leaves this machine.
    actions = []
    if files:
        actions.append(f"commit {len(files)} file(s) and push to {pr['headRefName']}")
    if replies:
        actions.append(f"post {len(replies)} repl{'y' if len(replies) == 1 else 'ies'} on #{number}")
    if files:
        print(f"{GREEN}Commit message:{RESET} {result['commit_message'].strip().splitlines()[0]}")
    while not yes:
        answer = ask(f"{BOLD}{' and '.join(actions).capitalize()}?{RESET} [y]es / [e]dit replies / [n]o: ", "yen")
        if answer == "e":
            replies = {k: v for k, v in edit_replies(replies, pending, tmp).items() if v}
            continue
        if answer == "n":
            info("Stopped. Nothing was committed or posted.")
            if files:
                info(f"The changes are still in {repo} (git diff).")
            info(f"Draft replies: {replies_path}")
            return 0
        break

    sha = None
    if files:
        git(dir, "add", "-A")
        msg = result["commit_message"].strip() or f"fix: address review comments on #{number}"
        run(["git", "-C", dir, "commit", "-q", "-F", "-"], input=msg + "\n")
        sha = git(dir, "rev-parse", "HEAD")
        try:
            git(dir, "push", "--quiet", "origin", f"HEAD:{pr['headRefName']}")
        except RuntimeError as e:
            die(f"Committed {sha[:7]} but the push failed, so no replies were posted.\n{e}")
        info(f"Pushed {sha[:7]} to {pr['headRefName']}")

    passed = [r[0] for r in results if r[1] is True]
    status = 0
    for item in pending:
        body = replies.get(item["key"])
        c = by_key.get(item["key"])
        if not body or not c:
            continue
        if sha and c["files_changed"]:
            body += f"\n\nFixed in {sha}."
            if passed:
                body += f" Checked with: {', '.join(passed)}."
        try:
            link = post_reply(item, body, owner, repo, number, dir)
            print(f"   {GREEN}✓{RESET} {item['key']} replied: {link}")
        except RuntimeError as e:
            warn(f"Couldn't post the reply to {item['key']}: {e}")
            status = 1
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        warn("Interrupted. Any changes Claude made are left in the repo (git status).")
        sys.exit(130)
    except RuntimeError as e:
        die(str(e))
