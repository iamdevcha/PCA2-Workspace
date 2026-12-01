#!/usr/bin/env bash
# Run the same git command in pca-backend-v2 and pca-frontend-v2.
#
#   ./g checkout -b PRP-123   create PRP-123 from latest staging in both repos
#   ./g checkout staging      switch both back to staging
#   ./g status                status of both
#   ./g pull                  pull both
#
# `checkout` always runs `git pull` on the current branch first.
# `checkout -b NAME` (no start point) switches to staging and pulls it first,
# so new branches always start from up-to-date staging.
#
# Exits non-zero if the command failed in either repo.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPOS=(pca-backend-v2 pca-frontend-v2)
BASE_BRANCH=staging

# New branch with no explicit start point → branch from BASE_BRANCH.
new_branch=0
if [ "$1" = "checkout" ] && { [ "$2" = "-b" ] || [ "$2" = "-B" ]; } && [ $# -eq 3 ]; then
  new_branch=1
fi

if [ $# -eq 0 ]; then
  sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
fi

yellow=$'\033[33m'; red=$'\033[31m'; reset=$'\033[0m'
status=0
for repo in "${REPOS[@]}"; do
  echo "${yellow}── $repo${reset}"
  dir="$ROOT/$repo"

  # checkout: pull the current branch first so we switch/branch from up-to-date code.
  if [ "$1" = "checkout" ]; then
    if [ $new_branch -eq 1 ]; then
      echo "switch to $BASE_BRANCH"
      if ! git -C "$dir" checkout "$BASE_BRANCH"; then
        echo "${red}!! could not switch to $BASE_BRANCH in $repo, skipping checkout${reset}" >&2
        status=1
        continue
      fi
    fi
    if git -C "$dir" rev-parse --abbrev-ref --symbolic-full-name '@{u}' >/dev/null 2>&1; then
      echo "pull ($(git -C "$dir" rev-parse --abbrev-ref HEAD))"
      if ! git -C "$dir" pull; then
        echo "${red}!! pull failed in $repo, skipping checkout${reset}" >&2
        status=1
        continue
      fi
    else
      echo "no upstream for $(git -C "$dir" rev-parse --abbrev-ref HEAD), skipping pull"
    fi
  fi

  if ! git -C "$dir" "$@"; then
    echo "${red}!! failed in $repo${reset}" >&2
    status=1
  fi
done
exit $status
