#!/bin/sh
# Validates Conventional Commits headers, branch names, and clean commit trailers.
set -eu

CONVENTIONAL_RE='^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([a-z0-9][a-z0-9._/-]*\))?!?: [a-z0-9].+'
BRANCH_RE='^(main|(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert|hotfix|release)/[a-z0-9][a-z0-9._-]*)$'
BANNED_TRAILER_RE='(co-authored-by:.*(claude|anthropic|copilot|openai|gemini)|generated with|noreply@anthropic\.com|claude\.ai|claude-session)'

check_header() {
  header="$1"
  case "$header" in
    Merge\ *|Revert\ \"*) return 0 ;;
  esac
  if ! printf '%s\n' "$header" | grep -Eq "$CONVENTIONAL_RE"; then
    printf 'Invalid Conventional Commit header: %s\n' "$header" >&2
    printf 'Expected: <type>(<optional-scope>): <lowercase imperative description>\n' >&2
    return 1
  fi
}

check_body() {
  body="$1"
  if printf '%s\n' "$body" | grep -Eiq "$BANNED_TRAILER_RE"; then
    printf 'Commit message contains a disallowed attribution trailer.\n' >&2
    return 1
  fi
}

mode="${1:-}"
arg="${2:-}"

case "$mode" in
  commit-msg)
    [ -f "$arg" ] || { printf 'Commit message file not found: %s\n' "$arg" >&2; exit 1; }
    header="$(grep -v '^#' "$arg" | head -n 1 || true)"
    body="$(grep -v '^#' "$arg" || true)"
    check_header "$header"
    check_body "$body"
    ;;
  title)
    check_header "$arg"
    check_body "$arg"
    ;;
  branch)
    [ -n "$arg" ] || exit 0
    if ! printf '%s\n' "$arg" | grep -Eq "$BRANCH_RE"; then
      printf 'Invalid branch name: %s\n' "$arg" >&2
      printf 'Expected: main or <type>/<short-kebab-description>\n' >&2
      exit 1
    fi
    ;;
  range)
    for sha in $(git rev-list "$arg"); do
      header="$(git log -1 --format=%s "$sha")"
      body="$(git log -1 --format=%B "$sha")"
      check_header "$header"
      check_body "$body"
    done
    ;;
  *)
    printf 'Usage: %s <commit-msg|title|branch|range> <arg>\n' "$0" >&2
    exit 2
    ;;
esac
