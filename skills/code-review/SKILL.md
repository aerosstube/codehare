---
name: code-review
disable-model-invocation: true
description: "Run ONLY on explicit user invocation (/code-review or direct mention of the code-review skill). Never auto-trigger on general coding phrases. Autonomous deep code review for working trees, commits, branches, GitHub PRs, and GitLab MRs using a local stack (deterministic rule filtering, ready packets of changed functions, hybrid reviewer fan-out, and an independent critic for serious findings)."
argument-hint: "[empty - auto-detect | PR #NN | MR !NN | branch/commit | and fix]"
license: MIT
metadata:
  version: "2.0.0"
---

# Autonomous Local Code Review (`ocr` + Review Packet + Critic)

Run the full pipeline autonomously without unnecessary questions once the review target is clear. Do not modify repository code unless the user explicitly asks to fix findings.

## Model, Harness, and Tool Discovery

- **Model selection:** Stay model-agnostic. Inherit the host agent's currently configured model and reasoning effort by default, unless user-level rules or the active harness explicitly specify a reviewer or critic model.
- **On-demand tools:** Nothing in this stack runs in the background. Resolve `<skill-dir>` to the directory containing this `SKILL.md` file:

```bash
OCR="${OCR_BIN:-$(command -v ocr || { [ -x "$HOME/.local/bin/ocr" ] && echo "$HOME/.local/bin/ocr"; } || ls -1d "$HOME"/.nvm/versions/node/*/bin/ocr 2>/dev/null | tail -n 1 || true)}"
[ -n "$OCR" ] && PATH="$(dirname "$OCR"):$PATH"  # the npm version needs the node next to it
PACKET="<skill-dir>/scripts/review_packet.py"
```

If `ocr` is missing, note it in the report, list the changed files with `git diff --numstat -M <merge-base> <head>`, and read `git diff -W` instead of a packet. Never skip an installed tool for convenience.

## Step 0. Auto-Detect Review Target

Inspect `git config --get remote.origin.url` and select the mode:

1. **GitHub PR** (`PR #N`, `#N` in a GitHub repo, or `github.com/.../pull/N`).
   - Read metadata with `gh pr view <N> --json number,title,body,baseRefName,headRefName,baseRefOid,headRefOid`.
   - If the PR already has unresolved (`isResolved == false`) review threads, fetch them together with all replies using the GraphQL query in [references/github-pr-templates.md](references/github-pr-templates.md). Re-verify every open thread independently against the latest `HEAD_SHA` in Steps 3 and 5.
   - If this skill has already reviewed the PR, find the commit of the last review for Step 2 and fetch it when it is not here:
     ```bash
     LAST=$(gh api --paginate "repos/<owner>/<repo>/pulls/<N>/reviews" --jq '.[] | select(.body | contains("## Review comments")) | .commit_id' | tail -n 1)
     git cat-file -e "$LAST^{commit}" || git fetch origin "$LAST"
     ```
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

## Step 1. Materialize Target Code

Get the exact revision under review without switching branches or polluting `git status`.

1. **Hide local tooling files:** Check `$(git rev-parse --path-format=absolute --git-common-dir)/info/exclude` (shared across the main repo and all linked worktrees). Append `.opencodereview/` if absent. Never modify the repository's `.gitignore`.
2. **Inherit rules in linked worktrees:** Compute `MAIN_ROOT=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")` and `CUR_ROOT=$(git rev-parse --show-toplevel)`. If `CUR_ROOT != MAIN_ROOT`, copy a missing `.opencodereview/rule.json` from `$MAIN_ROOT` into `$CUR_ROOT`.
3. **Create a working directory** for this review. Print the path and use it literally from then on, shell variables rarely survive between calls:
   ```bash
   CR="${TMPDIR:-/tmp}/code-review/$(basename "$MAIN_ROOT")"
   mkdir -p "$CR" && WORK=$(mktemp -d "$CR/review.XXXXXX") && echo "$WORK"
   ```
4. **Resolve target root `ROOT`:** If reviewing the working tree, or `git rev-parse HEAD` already equals `HEAD_SHA` and `git status --porcelain` is empty, set `ROOT=$CUR_ROOT`. Otherwise (PR, MR, branch, or commit), materialize a read-only snapshot via `git archive` without checkout or extra worktrees. For an explicit commit or branch, set `HEAD_SHA=$(git rev-parse <ref>)`.
   ```bash
   ROOT="$WORK/code"
   mkdir "$ROOT" && git archive -o "$WORK/code.tar" "$HEAD_SHA" && tar -xf "$WORK/code.tar" -C "$ROOT" && rm "$WORK/code.tar"
   ```
   Stop if this command fails, and never reuse a snapshot of an earlier run, it may be incomplete. Search and read code in `ROOT`. Always verify inline-comment line numbers against `git show "${HEAD_SHA}:<path>"`.

## Step 2. File Selection, Rules, and the Review Packet

None of this needs an LLM.

1. **Files.** Let `ocr` select them and keep the answer in a file:
   ```bash
   "$OCR" delegate preview --format json [mode flags] > "$WORK/preview.json"
   ```
2. **Repository guidance**, when present: `REVIEW.md` at the repository root (highest priority for domain checklist and invariants), then `AGENTS.md` or `CLAUDE.md`.
3. **Areas.** Up to ~15 reviewable files, or one subsystem: a single area, skip `--areas`. Otherwise partition `reviewable_files` by subsystem into `$WORK/areas.json`, `{"<area>": ["<path>", ...]}`.
4. **Packet.** The script takes the revisions from the preview and puts every changed line, its line number in the reviewed version, and the whole functions around it into parts that fit into one read each. Every packet starts with the `ocr` rules for its files, built-in ones merged with `.opencodereview/rule.json`, and the names of the changed files that it does not show, mostly tests, documents, lock files, and deleted files:
   ```bash
   python3 "$PACKET" --preview "$WORK/preview.json" --ocr "$OCR" [--areas "$WORK/areas.json"] [--since "$LAST"] --out "$WORK/packet"
   ```
   It also takes code, contracts, and configuration in formats that `ocr` leaves out as `unsupported_ext`, such as `.wit` or `go.mod`. It fails and names the files when one is in no area or in two. When a change has only documents or tests, there are no areas, read its `git diff` instead. It prints the `base`, the size in characters and the part files of every area, and how many files are `only_listed` and why. Look into anything it lists under `warnings`. If the packet of an area would fill more than about a quarter of the reviewer's context window, at 2-3 characters per token, split that area further.
5. **Later rounds.** With `--since` the packet has only the files whose change is not the same as in the last review, and shows what is new in them. A rebase or a merge of the base branch does not count as new. Verify the open threads, review the packet, and read the failed CI checks with `gh pr checks <N>`. Run the script again without `--since` and review the whole PR when `new_lines` is more than a third of `all_lines`, when the last reviewed commit cannot be fetched, or when the user asks for a full review. No areas in the output means that only the threads are left.

## Step 3. Review in One Pass

Tokens are spent on re-reading: each request sends everything read so far once more. Reviewers that read whole files fill their context, get it compacted, and start over, and that second round finds next to nothing.

**Every reviewer follows these rules. Copy them into the prompt of each subagent.**

1. **Read the whole packet first,** all parts in one step with parallel calls. Do not open a changed file again only to see the code that the packet already shows.
2. **Open other code to answer a concrete question,** such as who calls this, what does it return, who else takes this lock. Read the range that answers it, not the whole file, and put independent lookups into one step.
3. **Prove claims with code.** Back every claim about callers, trait or interface implementations, reachability from untrusted input, or caller-visible behavior with places you found by search and read, and cite `file:line`. `rg -nw <name>` also sees macros, function references, and code for other platforms, without `rg` use `grep -rnw <name> .`. For a common name count first with `rg -cw <name>`, then narrow by call syntax, qualified path, or directory. The version before the change is `git show "<base>:<path>"`, the history is `git --no-pager log` and `git --no-pager blame`. In zsh quote globs and keep the braces in `"${REV}:<path>"`, without them zsh eats the start of the path.
4. **Look beyond the changed lines** for regressions of existing callers, persisted state, wire and ABI compatibility, concurrency, error paths, platform differences, and end users.
5. **Try to disprove each suspicion yourself** before reporting it. Look for the guard, caller contract, platform condition, or test that makes it impossible. That the problem was there before does not disprove it when the change touches this code or claims to fix it.
6. **Keep a coverage list** with every file of the packet, they start with `=== `. Each one ends as `reviewed` or `skipped` with a concrete reason. Never stop at the first bug. Files that are only listed need no line-by-line review. Open a test when a finding or a fix depends on it, above all to see whether it reaches the changed branch and would fail without the change, and a deleted file when others may still need it. Do not open files marked `secret_exclude`, report that they are part of the change.
7. **Then stop.** The review is over when every file is covered and every suspicion is confirmed or disproved. Do not go through the same code a second time. If the context window is about to run out earlier, answer before it gets compacted and mark the rest as `skipped`, the lead hands it to a fresh reviewer.

**Severity** is what happens in realistic use, not how hard the fix is or how sure you are:

- `Blocker`: must not be merged. The build or start breaks, data is lost or damaged, a security hole opens, or a common action crashes.
- `Major`: users or callers will run into wrong behavior, a broken contract, or a regression of something that worked.
- `Minor`: wrong only in a rare case, or with a small consequence.
- `Nitpick`: nothing goes wrong, but a small cleanup is worth it.

**Who reviews:**

- **One area:** a single reviewer in a single pass, keeping full cross-file context in one window. Give the packet to one fresh subagent when this conversation wrote the code or already holds other work, a fresh reader is not biased and does not drag the old conversation through every request. Review it yourself only in a conversation that was started for this review, its later rounds included, or without subagents.
- **Several areas:** launch all area reviewers in parallel in one wave. Pass each one the rules and severities above, the paths of its packet parts, the concrete `ROOT`, repository path and `base` (subshells do not inherit your shell variables), and the paths of the repository guidance and the PR description. Send files that come back `skipped` for lack of room to a fresh reviewer.

## Step 4. Critic for Serious Findings

1. Merge duplicates that several reviewers reported.
2. **`Blocker` and `Major`:** a wrong one costs the author the most, so each gets an independent check, however small the diff is. If there is at least one and subagents are available, launch **one clean, read-only critic subagent** with a strong reasoning model (inheriting the active model/effort unless configured otherwise). Enforce an **asymmetric information boundary**: give it only the findings with place and scenario, the packet parts of the files involved, `ROOT`, `base`, the severity definitions, and rules 2 and 3 of Step 3, **never** the severity you chose, the reviewer's chain of thought, or narrative justifications. It tries to disprove each finding and answers `confirmed`, `disproved`, or `unclear` with the `file:line` that decides it and the severity it would give. Without subagents do the same check yourself.
3. **`Minor` and `Nitpick`:** the reviewer's own check from Step 3 is enough, do not launch a critic for them.
4. **Drop** what was disproved, subjective style preferences, issues already enforced by standard formatters/linters (`rustfmt`, `clippy`, `golangci-lint`, `eslint`, compilers), and problems that were there before in code that the change neither touches nor claims to fix. Do not drop a real problem because it is small or the confidence is moderate. Keep what is `unclear`, say what could not be verified, and lower the severity if the scenario stays unproven.

## Step 5. Report, Fix Loop, and Publication

- **Local diff / branch / commit / GitLab MR:** Output a concise structured review report in chat:
  - Coverage (`reviewed X of Y files`, `skipped` files with reasons, and how many were only listed, such as tests).
  - Findings grouped by severity (`Blocker`, `Major`, `Minor`, `Nitpick`) with exact `file:line` references, the code that proves them, and concrete diff patches for non-trivial fixes.
  - Caller or user-visible behavioral impact section (only when actual behavioral changes exist).
  - Do not post comments directly onto a GitLab MR unless the user explicitly asks.
- **GitHub PR publication:** Read [references/github-pr-templates.md](references/github-pr-templates.md) and publish directly under the user's GitHub account via `gh api` using pure native GitHub Markdown + HTML (zero SaaS branding, zero external SVG assets, zero AI attribution trailers or robot emojis), honoring any domain checks in the repo's `REVIEW.md`:
  - **Single updating `Code Review Summary`:** Top bar (`Verdict`, `Merge Risk`, reviewed commit, unresolved count), brief executive summary, compact Review Check table, and collapsible `<details><summary>` drawers indented with `<dl><dd>` (`Architecture & Security risk` with nested `Review details`, `Walkthrough` tables + effort estimate, `Pre-merge checks` with failed/warnings expanded and passed/full details collapsed, and `Findings`). Update the existing summary comment in place via `PATCH` on re-reviews.
  - **PR Review body (`## Review comments`):** Collapsible severity groups under `Inline Comments` with `<ol><li>` clickable `#discussion_r<id>` links (populated via `PUT .../reviews/<review_id>` right after creating the review) and optional nested `Architecture context`, followed by collapsible `📋 Prompt to fix all issues` and muted `<h6><details><summary>ℹ️ Review info</summary>` (`Run configuration`, `Commits` with unquoted auto-linked SHAs, `Files selected for processing`).
  - **Inline diff comments and anchors:** Compact header (`<icon> **Severity** · **Category** · **Quick win / Moderate lift / Heavy lift**`), bold 1-line imperative title, 1-2 short paragraphs explaining the failure scenario and fix, then either a clickable ```` ```suggestion ```` block (for exact 1-5 line in-hunk replacements) or a collapsed `<details><summary>Proposed fix</summary>`, plus a collapsed `<details><summary>📋 Prompt to fix issue</summary>`. Anchor multi-line blocks with `start_line` + `start_side` and `line` + `side` (`start_line < line`, all lines inside one diff hunk); use single-line `line` only for single-line bugs and never anchor a single-line comment on a block's opening header line (`fn ... {`, `enum ... {`, `match ... {`, `... = [`, `.or_else(|| {`).
  - **Re-review and interactive thread resolution:** For every open thread with a new commit or developer reply, independently verify it in the code at `HEAD_SHA` and reply with a collapsed `<details><summary>Analysis chain</summary>`. If fixed, confirm with an unquoted auto-linked `✅ Addressed in commit <sha7>` and resolve via GraphQL `resolveReviewThread`. If the developer's objection holds up in code, withdraw the finding and resolve the thread. If incomplete or still broken, cite the exact `file:line` and leave the thread open.
- **If the user requested "review and fix":** Apply fixes for `Blocker` and `Major` findings, run the project's build/test/lint checks, and re-verify the resulting diff.
- **Cleanup:** Delete the working directory of this review by its literal path when the report is out.
