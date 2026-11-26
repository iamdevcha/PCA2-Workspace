# Jump between the PCA V2 root and its repos.
#
#   pca frontend   cd into pca-frontend-v2
#   pca backend    cd into pca-backend-v2
#   pca .          cd into the PCA V2 root
#
# A script can't change your shell's directory when run directly, so this
# file defines a function. Load it from ~/.zshrc:
#
#   source "/Users/charreljameeramis/Documents/GitHub/PCA V2/pca.sh"

PCA_ROOT="/Users/charreljameeramis/Documents/GitHub/PCA V2"

pca() {
  case "$1" in
    frontend|fe|f) cd "$PCA_ROOT/pca-frontend-v2" ;;
    backend|be|b)  cd "$PCA_ROOT/pca-backend-v2" ;;
    .|root|"")     cd "$PCA_ROOT" ;;
    *)
      echo "usage: pca [frontend|backend|.]" >&2
      return 1
      ;;
  esac
}

# Tab completion (zsh)
if [ -n "$ZSH_VERSION" ]; then
  _pca() { compadd frontend backend . ; }
  (( $+functions[compdef] )) && compdef _pca pca
fi
