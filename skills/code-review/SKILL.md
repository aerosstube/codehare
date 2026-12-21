---
name: code-review
disable-model-invocation: true
description: "Run ONLY on explicit user invocation (/code-review or direct mention of the code-review skill). Never auto-trigger on general coding phrases. Autonomous deep code review for working trees, commits, branches, GitHub PRs, and GitLab MRs using a local on-demand stack (deterministic rule filtering, call-graph analysis, slot-limited LSP, hybrid reviewer fan-out, and an independent falsification critic)."
argument-hint: "[empty - auto-detect | PR #NN | MR !NN | branch/commit | and fix]"
license: MIT
metadata:
  version: "1.0.0"
---

# Autonomous Local Code Review (`ocr` + `codebase-memory` + `serena` + Critic)

Run the full pipeline autonomously without unnecessary questions once the review target is clear. Do not modify repository code unless the user explicitly asks to fix findings.

## Model, Harness, and Tool Discovery

- **Model selection:** Stay model-agnostic. Inherit the host agent's currently configured model and reasoning effort by default, unless user-level rules or the active harness explicitly specify a reviewer or critic model.
- **On-demand tools:** Nothing in this stack needs to run as a permanent background MCP server. Invoke tools from the shell on demand. Resolve `<skill-dir>` to the directory containing this `SKILL.md` file:

```bash
OCR="${OCR_BIN:-$(command -v ocr || { [ -x "$HOME/.local/bin/ocr" ] && echo "$HOME/.local/bin/ocr"; } || ls -1d "$HOME"/.nvm/versions/node/*/bin/ocr 2>/dev/null | tail -n 1 || true)}"
CBM="${CBM_BIN:-$(command -v codebase-memory-mcp || { [ -x "$HOME/.local/bin/codebase-memory-mcp" ] && echo "$HOME/.local/bin/codebase-memory-mcp"; } || true)}"
SERENA="${SERENA_CLI:-<skill-dir>/scripts/serena_cli.py}"
```

If any tool is missing from `PATH`, note the missing binary in the report and continue with the available layers. Never skip an installed tool for convenience.

## Step 0. Auto-Detect Review Target

Inspect `git config --get remote.origin.url` and select the mode:

1. **GitHub PR** (`PR #N`, `#N` in a GitHub repo, or `github.com/.../pull/N`).
   - Read metadata with `gh pr view <N> --json number,title,body,baseRefName,headRefName,baseRefOid,headRefOid`.
   - If the PR already has unresolved (`isResolved == false`) review threads, fetch them together with all replies using the GraphQL query in [references/github-pr-templates.md](references/github-pr-templates.md). Re-verify every open thread independently against the latest `HEAD_SHA` in Steps 3 and 5.
   - Fetch base and PR head with **two separate commands** (never combine two refs in one `git fetch`, or `FETCH_HEAD` becomes ambiguous):
     ```bash
     git fetch origin <baseRefName>
     git fetch origin pull/<N>/head
     HEAD_SHA=$(git rev-parse FETCH_HEAD)
     ```
     Review `origin/<baseRefName>..$HEAD_SHA` without switching or touching the working tree. If fetching is impossible, fall back to `gh pr diff <N>` and still run `ocr delegate rule`.
2. **GitLab MR** (`MR !N`, `#N` in a GitLab repo, or `.../merge_requests/N`).
   - Read metadata with `glab mr view <N>` or `glab api`.
   - Fetch base and MR head with two separate commands (`git fetch origin <target_branch>`, then `git fetch origin merge-requests/<N>/head`, `HEAD_SHA=$(git rev-parse FETCH_HEAD)`) without touching the working tree and review `origin/<target_branch>..$HEAD_SHA`.
3. **Explicit commit or branch:** pass `-c <hash>` or `--from <ref> [--to <ref>]`.
4. **Dirty working tree** (`git status --porcelain` is non-empty): working-tree mode (`$OCR delegate preview`).
5. **Clean feature branch:** compare against default branch (`$OCR delegate preview --from <main|master>`).
6. **Clean default branch (`main` / `master`):** review the latest commit (`$OCR delegate preview -c HEAD`).

## Step 1. Materialize Target Code, Configs, Call Graph, and LSP

The `codebase-memory` call graph and `serena` LSP are mandatory verification layers, not optional extras. Set them up for the exact revision under review without switching branches or polluting `git status`.

1. **Hide local tooling files:** Check `$(git rev-parse --path-format=absolute --git-common-dir)/info/exclude` (shared across the main repo and all linked worktrees). Append `.cbmignore`, `.serena/`, and `.opencodereview/` if absent. Never modify the repository's `.gitignore`.
2. **Inherit configs in linked worktrees:** Compute `MAIN_ROOT=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")` and `CUR_ROOT=$(git rev-parse --show-toplevel)`. If `CUR_ROOT != MAIN_ROOT`, copy any missing `.opencodereview/rule.json` and `.serena/project.yml` from `$MAIN_ROOT` into `$CUR_ROOT`.
3. **Auto-configure Serena (`.serena/project.yml`):** If still missing, detect primary languages (`Cargo.toml` -> `rust`, `Package.swift` -> `swift`, `go.mod` -> `go`, `tsconfig.json`/`package.json` -> `typescript`, `pyproject.toml`/`requirements.txt` -> `python`) and write a minimal `.serena/project.yml` with `language_servers` and `ignored_paths` (`target/**`, `.build/**`, `node_modules/**`, `dist/**`, `vendor/**`, `.venv/**`).
4. **Auto-configure `.cbmignore`:** In the main repository (`CUR_ROOT == MAIN_ROOT`), create `.cbmignore` with build artifacts and generated output directories if missing.
5. **Resolve target root `ROOT`:** If reviewing the working tree or `git rev-parse HEAD` already equals `HEAD_SHA`, set `ROOT=$CUR_ROOT`. Otherwise (PR, MR, branch, or commit), materialize a read-only snapshot via `git archive` without checkout or extra worktrees. For an explicit commit or branch, set `HEAD_SHA=$(git rev-parse <ref>)`.
   ```bash
   CR="${TMPDIR:-/tmp}/code-review/$(basename "$MAIN_ROOT")"
   SNAP="$CR/${HEAD_SHA:0:12}"
   [ -d "$SNAP" ] || { mkdir -p "$SNAP" && git archive "$HEAD_SHA" | tar -x -C "$SNAP"; }
   [ -f "$MAIN_ROOT/.serena/project.yml" ] && { mkdir -p "$SNAP/.serena" && cp "$MAIN_ROOT/.serena/project.yml" "$SNAP/.serena/"; }
   [ -f "$MAIN_ROOT/.cbmignore" ] && cp "$MAIN_ROOT/.cbmignore" "$SNAP/"
   ROOT="$SNAP"
   ```
   Use `ROOT` for graph indexing, LSP queries, and reading full files. Always verify inline-comment line numbers against `git show "$HEAD_SHA:<path>"`.
6. **Index call graph for `ROOT`:** Run at the start of every review and record the `project` name from the JSON output.
   ```bash
   "$CBM" cli --quiet index_repository "{\"repo_path\":\"$ROOT\"}"
   ```
   Prune only stale temporary `code-review` snapshot projects from `$CBM cli --quiet list_projects` (those whose `root_path` is inside a `code-review/` snapshot directory and no longer exists on disk) via `delete_project`. Never delete unrelated repository projects.
7. **Warm Serena LSP on `ROOT`:** Run one initial `batch` call (see Step 3) with `get_symbols_overview` on a modified source file. `serena_cli.py` enforces a machine-wide concurrency limit (`--slots 2` by default) so concurrent calls queue safely without RAM spikes.
8. **Graceful degradation:** If a tool genuinely fails to launch or has no language server for the target language, record the exact error in the report and proceed. Never skip graph or LSP simply because a PR is large or not checked out.

## Step 2. Deterministic File Selection and Rules (`ocr`)

Run **both** local `ocr` commands without an LLM (`ocr delegate rule` merges built-in language rules with `.opencodereview/rule.json`):

```bash
"$OCR" delegate preview --format json [mode flags]
"$OCR" delegate rule --format json [same flags] <paths from reviewable_files>
```

If `reviewable_files` exceeds 30 files, do not pass hundreds of paths on one command line and do not skip the step: pass 1-2 representative paths per language and top-level directory (or run in batches) to collect every applicable rule group. Never pass files longer than 8000 characters to `--background-file` (`ocr` enforces an 8000-char cap); read them directly instead.

In parallel, read repository guidance when present:

- `REVIEW.md` at repository root (highest priority for domain checklist and invariants).
- `AGENTS.md` or `CLAUDE.md` at repository root.

## Step 3. Deep Codebase-Aware Diff Review

Maintain an explicit coverage checklist for every file in `reviewable_files` (`path`, `status`). Never stop at the first bug. Every file must end up marked `reviewed` or `skipped` with a concrete reason.

- **Graph and LSP verification are required:** Back every claim about callers, trait/interface implementations, reachability from untrusted input, or caller-visible behavior changes with a concrete `codebase-memory` or `serena` query on `ROOT`, and cite that query in the finding. Treat `grep`/`rg` as supplementary only (macros, string literals, configs, generated files).

1. Read the clean diff with `git --no-pager diff --no-ext-diff --no-textconv --no-color` (or `git --no-pager show` for a single commit; read untracked files in full). If `excluded_files` contains a deleted file with a public contract, inspect its prior revision for breaking-change context.
2. **Batch LSP queries through `serena_cli.py`:** Group queries per file or subsystem into one `batch` invocation because each invocation starts and cleanly tears down the LSP. Run `get_symbols_overview` first to get exact language-specific `name_path` values — formats vary by LSP (for example `impl Type/method` in `rust-analyzer`, bare `MethodName` in `gopls`, and `Class/method` in Python or TypeScript) — then pass those exact `name_path` strings into `find_symbol` and `find_referencing_symbols`. When `ROOT` is a Rust snapshot, prefix with `CARGO_TARGET_DIR="$CR/target"` to reuse a warm build cache (do not set `CARGO_TARGET_DIR` when reviewing the live working tree).
   ```bash
   # Pass 1: discover exact LSP-native name_path strings
   CARGO_TARGET_DIR="$CR/target" "$SERENA" --project "$ROOT" batch '[
     {"tool":"get_symbols_overview","args":{"relative_path":"path/to/file"}}
   ]'

   # Pass 2: query symbol bodies and references using exact name_path values from Pass 1
   CARGO_TARGET_DIR="$CR/target" "$SERENA" --project "$ROOT" batch '[
     {"tool":"find_symbol","args":{"name_path_pattern":"<exact name_path>","relative_path":"path/to/file","include_body":true}},
     {"tool":"find_referencing_symbols","args":{"name_path":"<exact name_path>","relative_path":"path/to/file"}}
   ]'
   ```
3. **Call-graph queries through `codebase-memory-mcp cli`:** Queries against the indexed `ROOT` project are near-instant. If a symbol name is ambiguous, re-query using the exact `qualified_name` returned.
   ```bash
   "$CBM" cli --quiet trace_path '{"project":"<ROOT project>","function_name":"<fn>","direction":"inbound"}'
   "$CBM" cli --quiet search_graph '{"project":"<ROOT project>","name_pattern":"<pattern>"}'
   ```
4. Check `git --no-pager log` and `git --no-pager blame` whenever regression risk is suspected.
5. Explicitly assess behavioral regressions for existing callers, persisted state, wire/ABI compatibility, and end users.
6. **Hybrid execution and subagent reviewers:**
   - **Small / focused diffs** (up to ~15 reviewable files or within a single subsystem): review in a single pass yourself without spawning a subagent swarm, keeping full cross-file context in one window.
   - **Large multi-subsystem diffs and full audits:** partition `reviewable_files` by subsystem/domain and launch all area subagent reviewers in parallel in one wave. Pass each subagent the concrete resolved `ROOT`, the graph `project` name, ready-to-run `$CBM` and `$SERENA` commands with expanded paths (subshells do not inherit your shell variables), and the mandatory graph/LSP verification rule. Treat any finding without graph/LSP verification as low-confidence.

## Step 4. Independent Falsification Critic

Before publishing or reporting, challenge every candidate finding with falsification-first verification:

- When there are **3 or more candidate findings** (or **5+ reviewable files**) and subagents are available, launch **one clean, read-only critic subagent** using a strong reasoning model (inheriting the active model/effort unless configured otherwise). Enforce an **asymmetric information boundary**: give the critic ONLY the raw diff, the list of candidate findings, and read access to `ROOT` plus the exact `$CBM` and `$SERENA` commands — **never** include the reviewer's chain of thought or narrative justifications. The critic's job is to try to disprove each finding against real code, graph callers, and LSP references, assigning a confidence score `0-100`.
- For small diffs (or when subagents are unavailable), perform the same adversarial self-check directly: re-verify every symbol, import, platform guard (`#[cfg]`, build tags), and caller in the actual source files.
- Silently drop everything with confidence `< 80`, subjective style preferences, issues already enforced by standard formatters/linters (`rustfmt`, `clippy`, `golangci-lint`, `eslint`, compilers), and pre-existing problems unrelated to the changed code.

## Step 5. Report, Fix Loop, and Publication

- **Local diff / branch / commit / GitLab MR:** Output a concise structured review report in chat:
  - Coverage (`reviewed X of Y files`, plus `skipped` files with reasons).
  - Findings grouped by severity (`Blocker`, `Major`, `Minor`, `Nitpick`) with exact `file:line` references, graph/LSP verification notes, and concrete diff patches for non-trivial fixes.
  - Caller or user-visible behavioral impact section (only when actual behavioral changes exist).
  - Do not post comments directly onto a GitLab MR unless the user explicitly asks.
- **GitHub PR publication:** Read [references/github-pr-templates.md](references/github-pr-templates.md) and publish directly under the user's GitHub account via `gh api` using pure native GitHub Markdown + HTML (zero SaaS branding, zero external SVG assets, zero AI attribution trailers or robot emojis), honoring any domain checks in the repo's `REVIEW.md`:
  - **Single updating `Code Review Summary`:** Top bar (`Verdict`, `Merge Risk`, reviewed commit, unresolved count), brief executive summary, compact Review Check table, and collapsible `<details><summary>` drawers indented with `<dl><dd>` (`Architecture & Security risk` with nested `Review details`, `Walkthrough` tables + effort estimate, `Pre-merge checks` with failed/warnings expanded and passed/full details collapsed, and `Findings`). Update the existing summary comment in place via `PATCH` on re-reviews.
  - **PR Review body (`## Review comments`):** Collapsible severity groups under `Inline Comments` with `<ol><li>` clickable `#discussion_r<id>` links (populated via `PUT .../reviews/<review_id>` right after creating the review) and optional nested `Architecture context`, followed by collapsible `📋 Prompt to fix all issues` and muted `<h6><details><summary>ℹ️ Review info</summary>` (`Run configuration`, `Commits` with unquoted auto-linked SHAs, `Files selected for processing`).
  - **Inline diff comments and anchors:** Compact header (`<icon> **Severity** · **Category** · **Quick win / Moderate lift / Heavy lift**`), bold 1-line imperative title, 1-2 short paragraphs explaining the failure scenario and fix, then either a clickable ```` ```suggestion ```` block (for exact 1-5 line in-hunk replacements) or a collapsed `<details><summary>Proposed fix</summary>`, plus a collapsed `<details><summary>📋 Prompt to fix issue</summary>`. Anchor multi-line blocks with `start_line` + `start_side` and `line` + `side` (`start_line < line`, all lines inside one diff hunk); use single-line `line` only for single-line bugs and never anchor a single-line comment on a block's opening header line (`fn ... {`, `enum ... {`, `match ... {`, `... = [`, `.or_else(|| {`).
  - **Re-review and interactive thread resolution:** For every open thread with a new commit or developer reply, independently verify against `HEAD_SHA` via graph/LSP and reply with a collapsed `<details><summary>Analysis chain</summary>`. If fixed, confirm with an unquoted auto-linked `✅ Addressed in commit <sha7>` and resolve via GraphQL `resolveReviewThread`. If the developer's objection holds up in code, withdraw the finding and resolve the thread. If incomplete or still broken, cite the exact `file:line` and leave the thread open.
- **If the user requested "review and fix":** Apply fixes for `Blocker` and `Major` findings, run the project's build/test/lint checks, and re-verify the resulting diff.
- **Cleanup:** When `ROOT` is a temporary snapshot, delete its temporary project from `codebase-memory` (`"$CBM" cli --quiet delete_project '{"project":"<name>"}'`). Leave the snapshot directory and shared cache under `${TMPDIR:-/tmp}/code-review` for OS cleanup.
