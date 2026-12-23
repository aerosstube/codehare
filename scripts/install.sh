#!/bin/sh
# Installs the CodeHare `code-review` skill and, optionally, its local offline CLI dependencies.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILL_SRC="$REPO_ROOT/skills/code-review"
BIN_DIR="${CODEHARE_BIN_DIR:-$HOME/.local/bin}"

MODE="symlink"
AGENT="claude"
CUSTOM_DEST=""
WITH_DEPS=0
DEPS_ONLY=0
FORCE_DEPS=0
CHECK_ONLY=0

OCR_REPO="alibaba/open-code-review"

usage() {
  cat <<'EOF'
Usage: ./scripts/install.sh [options]

Options:
  --agent <name>   Target agent: claude (default), cursor, codex, gemini, opencode, all
  --dest <dir>     Install directly into a custom skills parent directory (creates <dir>/code-review)
  --symlink        Create a symlink to this checkout (default)
  --copy           Copy skill files instead of creating a symlink
  --with-deps      Also install the local CLI dependency (ocr) if it is missing
  --deps-only      Install the local CLI dependency without modifying skill directories
  --force-deps     Re-install ocr even if already present
  --check          Check installed local dependencies and exit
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
    --with-deps)
      WITH_DEPS=1
      shift
      ;;
    --deps-only)
      WITH_DEPS=1
      DEPS_ONLY=1
      shift
      ;;
    --force-deps)
      WITH_DEPS=1
      FORCE_DEPS=1
      shift
      ;;
    --check)
      CHECK_ONLY=1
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

detect_platform() {
  os="$(uname -s | tr '[:upper:]' '[:lower:]')"
  arch="$(uname -m)"
  case "$os" in
    darwin|linux) ;;
    *)
      printf 'Unsupported OS for automatic binary install: %s\n' "$os" >&2
      return 1
      ;;
  esac
  case "$arch" in
    x86_64|amd64) arch="amd64" ;;
    arm64|aarch64) arch="arm64" ;;
    *)
      printf 'Unsupported CPU architecture: %s\n' "$arch" >&2
      return 1
      ;;
  esac
  printf '%s-%s' "$os" "$arch"
}

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    printf 'Neither sha256sum nor shasum found to verify downloads.\n' >&2
    return 1
  fi
}

verify_checksum() {
  checksum_file="$1"
  asset_name="$2"
  downloaded_file="$3"
  expected="$(awk -v name="$asset_name" '$2 == name || $2 == "*" name {print $1; exit}' "$checksum_file")"
  if [ -z "$expected" ]; then
    printf 'Checksum entry not found for %s\n' "$asset_name" >&2
    return 1
  fi
  actual="$(sha256_file "$downloaded_file")"
  if [ "$actual" != "$expected" ]; then
    printf 'SHA-256 mismatch for %s: expected %s, got %s\n' "$asset_name" "$expected" "$actual" >&2
    return 1
  fi
}

find_bin() {
  name="$1"
  if command -v "$name" >/dev/null 2>&1; then
    command -v "$name"
    return 0
  fi
  if [ -x "$BIN_DIR/$name" ]; then
    printf '%s\n' "$BIN_DIR/$name"
    return 0
  fi
  if [ "$name" = "ocr" ]; then
    nvm_ocr="$(ls -1d "$HOME"/.nvm/versions/node/*/bin/ocr 2>/dev/null | tail -n 1 || true)"
    if [ -n "$nvm_ocr" ] && [ -x "$nvm_ocr" ]; then
      printf '%s\n' "$nvm_ocr"
      return 0
    fi
  fi
  return 1
}

check_deps() {
  missing=0
  printf 'CodeHare local dependency status:\n'
  for tool in ocr git python3; do
    if path="$(find_bin "$tool")"; then
      printf '  [ok]      %-20s %s\n' "$tool" "$path"
    else
      printf '  [missing] %-20s\n' "$tool"
      missing=1
    fi
  done
  for tool in rg gh glab; do
    if path="$(find_bin "$tool")"; then
      printf '  [ok]      %-20s %s\n' "$tool" "$path"
    else
      printf '  [opt]     %-20s not found\n' "$tool"
    fi
  done
  return "$missing"
}

install_ocr() {
  if [ "$FORCE_DEPS" -eq 0 ] && existing="$(find_bin ocr)"; then
    printf 'ocr already installed: %s\n' "$existing"
    return 0
  fi
  platform="$(detect_platform)"
  asset="opencodereview-${platform}"
  base_url="https://github.com/${OCR_REPO}/releases/latest/download"
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  printf 'Downloading %s...\n' "$asset"
  curl -fsSL "$base_url/sha256sum.txt" -o "$tmp/sha256sum.txt"
  curl -fsSL "$base_url/$asset" -o "$tmp/$asset"
  verify_checksum "$tmp/sha256sum.txt" "$asset" "$tmp/$asset"
  mkdir -p "$BIN_DIR"
  chmod +x "$tmp/$asset"
  mv "$tmp/$asset" "$BIN_DIR/ocr"
  rm -rf "$tmp"
  trap - EXIT
  printf 'Installed ocr -> %s/ocr\n' "$BIN_DIR"
}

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

if [ "$CHECK_ONLY" -eq 1 ]; then
  check_deps
  exit $?
fi

if [ "$WITH_DEPS" -eq 1 ]; then
  install_ocr
fi

if [ "$DEPS_ONLY" -eq 1 ]; then
  exit 0
fi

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
