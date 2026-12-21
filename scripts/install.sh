#!/bin/sh
# Installs the CodeHare `code-review` skill into one or more coding-agent skill directories.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILL_SRC="$REPO_ROOT/skills/code-review"

MODE="symlink"
AGENT="claude"
CUSTOM_DEST=""

usage() {
  cat <<'EOF'
Usage: ./scripts/install.sh [options]

Options:
  --agent <name>   Target agent: claude (default), cursor, codex, gemini, opencode, all
  --dest <dir>     Install directly into a custom skills parent directory (creates <dir>/code-review)
  --copy           Copy files instead of creating a symlink
  --symlink        Create a symlink to this checkout (default)
  -h, --help       Show this help message
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --agent)
      AGENT="${2:-}"
      shift 2
      ;;
    --dest)
      CUSTOM_DEST="${2:-}"
      shift 2
      ;;
    --copy)
      MODE="copy"
      shift
      ;;
    --symlink)
      MODE="symlink"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'Unknown option: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

install_to() {
  parent_dir="$1"
  target="$parent_dir/code-review"
  mkdir -p "$parent_dir"

  if [ -L "$target" ]; then
    rm "$target"
  elif [ -e "$target" ]; then
    printf 'Refusing to overwrite existing non-symlink directory: %s\n' "$target" >&2
    printf 'Move or remove it first, then re-run install.sh.\n' >&2
    exit 1
  fi

  if [ "$MODE" = "symlink" ]; then
    ln -s "$SKILL_SRC" "$target"
    printf 'Linked %s -> %s\n' "$target" "$SKILL_SRC"
  else
    cp -R "$SKILL_SRC" "$target"
    printf 'Copied %s -> %s\n' "$SKILL_SRC" "$target"
  fi
}

if [ -n "$CUSTOM_DEST" ]; then
  install_to "$CUSTOM_DEST"
  exit 0
fi

case "$AGENT" in
  claude)   install_to "$HOME/.claude/skills" ;;
  cursor)   install_to "$HOME/.cursor/skills" ;;
  codex)    install_to "$HOME/.codex/skills" ;;
  gemini)   install_to "$HOME/.gemini/skills" ;;
  opencode) install_to "$HOME/.config/opencode/skills" ;;
  all)
    install_to "$HOME/.claude/skills"
    install_to "$HOME/.cursor/skills"
    install_to "$HOME/.codex/skills"
    install_to "$HOME/.gemini/skills"
    install_to "$HOME/.config/opencode/skills"
    ;;
  *)
    printf 'Unsupported --agent value: %s\n' "$AGENT" >&2
    usage >&2
    exit 2
    ;;
esac
