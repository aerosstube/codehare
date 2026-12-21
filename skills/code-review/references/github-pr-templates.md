# GitHub PR Review Templates

Reference templates and `gh api` recipes for Step 5 of the `code-review` skill when publishing reviews to GitHub Pull Requests.

## Formatting Rules

- **Pure native GitHub Markdown + HTML:** Use `<details>`, `<summary>`, `<dl><dd>`, `<h6>`, tables, and standard Unicode indicators. Never include external image/SVG assets, third-party SaaS branding or links, AI attribution trailers, model names, or robot emojis.
- **Tree indentation inside `<details>`:** Wrap the body of every `<details>` block in `<dl><dd><br> ... </dd></dl>` with a blank line after `<br>` and before `</dd>` so GitHub's GFM parser renders nested tables, lists, and fenced code blocks cleanly.
- **Bold text inside `<summary>`:** Use `<strong>...</strong>` instead of `**...**` inside `<summary>` tags, because GitHub does not reliably parse Markdown bold inside inline HTML summary elements.
- **Auto-linked commit SHAs:** Write short commit SHAs without backticks (e.g. `9cbe9dd`) in `✅ Addressed in commit <sha7>` and in `Commits`, so GitHub automatically renders them as clickable commit links.
- **Language:** Match the language of the repository's PR description and `REVIEW.md` (English by default).
- **Risk and severity indicators:**
  - Merge / Architecture risk: `🟢 Low` (or `🔵 Low` for Architecture risk), `🟡 Moderate`, `🔴 High`.
  - Finding severity: `🔴 **Blocker**`, `🟠 **Major**`, `🟡 **Minor**`, `🔵 **Nitpick**`.
  - Estimated fix lift: `**Quick win**`, `**Moderate lift**`, `**Heavy lift**`.
  - Check status: `✅` (passed), `⚠️` (warning), `❌` (failed).
- **GitHub comment size limit (65,536 chars):** In `Files selected for processing`, list every path when `N <= 80`; when `N > 80`, group by directory with file counts and list key high-risk files explicitly.

---

## 1. Top-Level Summary Comment (`Code Review Summary`)

Maintain a single updating top-level issue comment per PR. Create it via `POST /repos/<owner>/<repo>/issues/<N>/comments` on the first review, and update it in place via `PATCH /repos/<owner>/<repo>/issues/comments/<comment_id>` on subsequent rounds (matching the current user's latest comment containing `<!-- review-summary -->` or starting with `## Code Review Summary`).

````markdown
<!-- review-summary -->
## Code Review Summary

**Verdict:** `CHANGES REQUESTED` · **Merge Risk:** **🟡 Moderate** · **Reviewed Commit:** `<sha7>` · **Unresolved Findings:** `<N>`

<1-3 concise sentences summarizing what the PR changes, the main remaining risks, and what blocks merge (or confirming readiness to merge).>

| Review Check | Status | Commit | Notes |
| :--- | :--- | :--- | :--- |
| Code & Correctness Review | Passed / Findings | `<sha7>` | ... |
| Security & Safety Review | Passed / Findings | `<sha7>` | ... |
| Architecture & Performance Review | Passed / Findings | `<sha7>` | ... |
| PR Format, Scope & Verification | Passed / Warnings | `<sha7>` | ... |

<details>
<summary><strong>Architecture &amp; Security risk:</strong> <strong>🔵 Low</strong> · up to <code><sha7></code></summary>
<dl>
<dd>
<br>

<2-3 sentences summarizing architectural impact and trust boundaries.>

**Changed areas:** `dir/a`, `dir/b`, `dir/c`

<details>
<summary><strong>Review details</strong></summary>
<dl>
<dd>
<br>

- **Blast Radius:** ...
- **Trust Boundaries & Controls:** ...
- **Safety & Invariants:** ...
- **Rollout & Rollback:** ...

</dd>
</dl>
</details>

</dd>
</dl>
</details>

<details>
<summary><strong>Walkthrough</strong></summary>
<dl>
<dd>
<br>

<2-3 sentences giving a high-level summary of the changeset.>

**<Subsystem Group 1>**

| Layer / File(s) | Summary |
| :--- | :--- |
| **<Component or Layer>** <br> `path/a`, `path/b` | Concise summary of behavioral change. |

**<Subsystem Group 2>**

| Layer / File(s) | Summary |
| :--- | :--- |
| **<Component or Layer>** <br> `path/c` | Concise summary of behavioral change. |

**Estimated review effort:** `<1-5> (Low / Moderate / High)` | `~<N> minutes`

**Change:** `<Feature / Bug fix / Refactor>` · **Files reviewed:** `<X>/<Y>`

</dd>
</dl>
</details>

<details>
<summary><strong>Pre-merge checks: ✅ 3 · ❌ 1 · ⚠️ 1</strong></summary>
<dl>
<dd>
<br>

<strong>❌ Failed / ⚠️ Warning checks: 2</strong>

| Check | Details |
| :--- | :--- |
| ❌ `REVIEW.md` Invariants | Violated invariant summary.<br><br>**Resolution:** Concrete code change required before merge. |
| ⚠️ Description & Verification | Short summary of what is missing.<br><br>**Resolution:** Concrete action required to satisfy the check. |

<details>
<summary><strong>✅ Passed checks: 3 passed</strong></summary>
<dl>
<dd>
<br>

| Check | Explanation |
| :--- | :--- |
| ✅ Title & Branch Conventions | Short explanation. |
| ✅ Out-of-Scope Changes | Short explanation. |
| ✅ Build, Lint & Tests | Actual check results (`fmt`, linter, test suite, file limits). |

<details>
<summary><strong>Full details: Build, Lint &amp; Tests</strong></summary>
<dl>
<dd>
<br>

Detailed breakdown or summarized check output (include only when important evidence does not fit in the table cell).

</dd>
</dl>
</details>

</dd>
</dl>
</details>

</dd>
</dl>
</details>

<details>
<summary><strong>Findings: 🔴 0 · 🟠 2 · 🟡 1</strong></summary>
<dl>
<dd>
<br>

**Major**

1. [`path/to/file.rs:42-58`](https://github.com/<owner>/<repo>/pull/<N>#discussion_r<id1>) — One-line title. Concrete failure scenario and minimal fix.
2. [`path/to/other.rs:120-145`](https://github.com/<owner>/<repo>/pull/<N>#discussion_r<id2>) — One-line title. Concrete failure scenario and minimal fix.

**Minor**

3. [`path/to/third.rs:81`](https://github.com/<owner>/<repo>/pull/<N>#discussion_r<id3>) — One-line title. Concrete failure scenario and minimal fix.

</dd>
</dl>
</details>
````

Notes:
- When all pre-merge checks pass, omit the `Failed / Warning checks` block and use `<strong>Pre-merge checks: ✅ 4 passed</strong>`.
- When unresolved findings equal `0`, replace the `Findings` `<details>` block with a single line `**Findings:** None.` (on re-reviews you may add a collapsed `<details><summary><strong>Resolved findings: N</strong></summary>` listing closed items and unquoted fix SHAs).

---

## 2. PR Review Body (`POST .../pulls/<N>/reviews` -> `PUT .../pulls/<N>/reviews/<review_id>`)

Posted once per review round (`event: "COMMENT"`). Omit empty severity groups. Submit the `POST` with `comments[]` first, then fetch the created inline comment URLs and update the review `body` via `PUT` so every `<ol><li>` item links directly to its `#discussion_r<id>` thread.

````markdown
## Review comments

#### Inline Comments

<dl><dd>

<details>
<summary>&nbsp;&nbsp;🟠 <strong>Major</strong> · 2</summary>

<dl><dd>

<ol>
<li><a href="https://github.com/<owner>/<repo>/pull/<N>#discussion_r<id1>">One-line imperative title of finding 1.</a> · <code>path/to/file.rs:42-58</code> · <strong>Functional Correctness</strong> · <strong>Quick win</strong>

<details>
<summary>&nbsp;&nbsp;Architecture context</summary>
<dl>
<dd>
<br>

Optional nested block — include only when the finding crosses module boundaries, contracts, or system-wide invariants.

</dd>
</dl>
</details>

</li>
<li><a href="https://github.com/<owner>/<repo>/pull/<N>#discussion_r<id2>">One-line imperative title of finding 2.</a> · <code>path/to/other.rs:120-145</code> · <strong>Security</strong> · <strong>Heavy lift</strong></li>
</ol>

</dd></dl>

</details>

<details>
<summary>&nbsp;&nbsp;🟡 <strong>Minor</strong> · 1</summary>

<dl><dd>

<ol>
<li><a href="https://github.com/<owner>/<repo>/pull/<N>#discussion_r<id3>">One-line imperative title of finding 3.</a> · <code>path/to/third.rs:81</code> · <strong>Maintainability</strong> · <strong>Quick win</strong></li>
</ol>

</dd></dl>

</details>

</dd></dl>

---

<details>
<summary>📋 Prompt to fix all issues</summary>
<dl>
<dd>

```text
Verify each finding against current code before editing. Fix only still-valid issues, keep changes minimal, and run checks after fixing.

Major:
- @path/to/file.rs:42-58: <Self-contained fix instruction naming exact symbols and verification.>
- @path/to/other.rs:120-145: <Self-contained fix instruction.>

Minor:
- @path/to/third.rs:81: <Self-contained fix instruction.>
```

</dd>
</dl>
</details>

<h6>
<details>
<summary>ℹ️ Review info</summary>
<dl>
<dd>
<br>

<details>
<summary>⚙️ Run configuration</summary>
<dl>
<dd>
<br>

- **Repository**: [<owner>/<repo>](<https://github.com/<owner>/<repo>>)
- **Branch**: [<headRefName>](<https://github.com/<owner>/<repo>/tree/<headRefName>>)
- **Commit**: [<sha7>](<https://github.com/<owner>/<repo>/commit/<full_sha>>)
- **Scope**: Full PR diff (or Incremental)
- **Rules**: `REVIEW.md` + `ocr`
- **Analysis**: `codebase-memory` (call graph) + `serena` (LSP)

</dd>
</dl>
</details>

<details>
<summary>🔀 Commits</summary>
<dl>
<dd>
<br>

Reviewing files changed between <base_sha7> and <head_sha7>.

</dd>
</dl>
</details>

<details>
<summary>📄 Files selected for processing: <N></summary>
<dl>
<dd>
<br>

* `path/to/file1`
* `path/to/file2`

</dd>
</dl>
</details>

</dd>
</dl>
</details>
</h6>
````

If a follow-up pass finds zero new inline issues, keep only `## Review comments`, a single line `No new actionable findings on <sha7>.`, and the `<h6><details><summary>ℹ️ Review info</summary>...</details></h6>` block.

---

## 3. Inline Comment on Diff Lines (`comments[]`)

### Anchoring Rules

- **Multi-line block** (function, `match` arm, `enum`, condition, field list, multi-line expression): pass `start_line`, `start_side`, `line`, `side` (`start_line < line`, every line between them inside the same diff hunk).
- **Single-line bug:** pass only `line` and `side` (never pass `start_line == line`, which returns HTTP `422` from GitHub).
- **Forbidden anchor:** never attach a single-line comment to a block's opening header line (`fn ... {`, `enum ... {`, `match ... {`, `... = [`, `.or_else(|| {`), because GitHub's Conversation tab renders context upwards from `line` and clips the buggy body below it.

### Inline Comment Body Template

````markdown
🟠 **Major** · **Functional Correctness** · **Quick win**

**One-line imperative title of the finding.**

<1-2 short paragraphs: concrete failure scenario with exact symbols, `file:line` references, and the graph/LSP query used to verify it.>

<1 short sentence describing the concrete fix.>

<!-- Option A: exact 1-5 line replacement matching the anchored line or start_line..=line -->
```suggestion
exact replacement line(s) matching anchored line or start_line..=line
```

<!-- Option B: multi-hunk, multi-file, or larger patch sketch -->
<details>
<summary>Proposed fix</summary>
<dl>
<dd>
<br>

```diff
-old code
+new code
```

Short note on companion call-site updates if needed.

</dd>
</dl>
</details>

<details>
<summary>📋 Prompt to fix issue</summary>
<dl>
<dd>

```text
Verify this finding against current code before editing. Fix only if still valid, keep changes minimal, and validate.

Review comment at @path/to/file.rs lines 42-58:
<Self-contained instruction: exact symbols/conditions to update, edge cases to cover, and test to run.>
```

</dd>
</dl>
</details>
````

Suggested categories: `Functional Correctness`, `Security`, `Memory & FFI Safety`, `API & ABI Compatibility`, `Concurrency`, `Performance`, `Cross-Platform`, `Maintainability`, `Build & Hygiene`, `Tests`.

---

## 4. Re-Review Verification, Developer Replies, and Thread Resolution

On any re-review or follow-up pass, fetch all unresolved (`isResolved == false`) `reviewThreads` along with their replies (`comments(first: 20)`). Never accept a reply at face value: verify each open thread against the fresh `HEAD_SHA` via `codebase-memory`, `serena`, and source inspection, then pick one of three outcomes.

### Case A — Fixed (Reply and Mark `Resolved`)

````markdown
<details>
<summary>Analysis chain</summary>
<dl>
<dd>
<br>

Checks run on `<head_sha7>`:
- `<command / codebase-memory or serena query / test>` -> `<concise result>`

</dd>
</dl>
</details>

<1-2 short sentences confirming what changed in code and why the issue is closed.>

✅ Addressed in commit <fix_sha7>
````

Resolve the thread via GraphQL `resolveReviewThread`. If the root inline comment was posted by your own account and does not already end with this marker, you may also append `\n\n✅ Addressed in commit <fix_sha7>` via `PATCH /repos/<owner>/<repo>/pulls/comments/<comment_id>` so the addressed badge is immediately visible in Files Changed.

### Case B — Developer Objection Confirmed (Withdraw and Mark `Resolved`)

````markdown
<details>
<summary>Analysis chain</summary>
<dl>
<dd>
<br>

Checks run on `<head_sha7>`:
- `<graph / LSP query / inspected files and lines>` -> `<verified invariant>`

</dd>
</dl>
</details>

Confirmed intentional / not a bug: <concise factual reason referencing the verified code>. Withdrawing this finding.
````

Resolve the thread via GraphQL `resolveReviewThread`. If the verified invariant is worth remembering for future reviews, mention it in one line in chat (suggesting an addition to `REVIEW.md` without editing repo files unasked).

### Case C — Incomplete Fix or Unconfirmed Objection (Keep Open)

````markdown
<details>
<summary>Analysis chain</summary>
<dl>
<dd>
<br>

Checks run on `<head_sha7>`:
- `<command / query / inspection>` -> `<exact remaining gap>`

</dd>
</dl>
</details>

<1-2 short sentences identifying what still fails or why the objection does not eliminate the bug, citing exact `file:line`.>

Keeping this thread open until addressed.
````

Do **not** call `resolveReviewThread` in Case C.

---

## 5. Publication Commands (`gh api`)

### Create PR Review and Populate `#discussion_r<id>` Links

```bash
# 1. Submit the review with inline comments (review.json: commit_id, event="COMMENT", body, comments[])
REVIEW_ID=$(gh api repos/<owner>/<repo>/pulls/<N>/reviews --input review.json --jq '.id')

# 2. Fetch created inline comment URLs (`reviews/<id>/comments` returns null for line/start_line; use it for id/path/html_url)
gh api --paginate "repos/<owner>/<repo>/pulls/<N>/reviews/${REVIEW_ID}/comments" \
  --jq '.[] | {id, path, html_url}'

# Optional: verify actual start_line/line anchors via the pull-level comments endpoint
gh api --paginate "repos/<owner>/<repo>/pulls/<N>/comments" \
  --jq "[.[] | select(.pull_request_review_id == ${REVIEW_ID}) | {id, path, start_line, line, html_url}]"

# 3. Update the review body with real clickable #discussion_r<id> links
gh api -X PUT "repos/<owner>/<repo>/pulls/<N>/reviews/${REVIEW_ID}" --input review_body_linked.json
```

### Create or Update the Single Summary Comment

```bash
ME=$(gh api user --jq '.login')
SUMMARY_ID=$(gh api --paginate "repos/<owner>/<repo>/issues/<N>/comments" \
  --jq "[.[] | select(.user.login == \"$ME\" and ((.body | contains(\"<!-- review-summary -->\")) or (.body | startswith(\"## Code Review Summary\"))))] | last | .id // empty")

if [ -n "$SUMMARY_ID" ]; then
  gh api -X PATCH "repos/<owner>/<repo>/issues/comments/${SUMMARY_ID}" -F body=@summary.md
else
  gh api "repos/<owner>/<repo>/issues/<N>/comments" -F body=@summary.md
fi
```

### Read Open Threads with Replies, Reply, and Resolve via GraphQL

```bash
# 1. Fetch all unresolved review threads including reply history
gh api graphql -F owner='<owner>' -F repo='<repo>' -F number=<N> -f query='
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      reviewThreads(first: 100) {
        nodes {
          id
          isResolved
          path
          startLine
          line
          comments(first: 20) {
            nodes {
              databaseId
              author { login }
              createdAt
              url
              body
            }
          }
        }
      }
    }
  }
}' --jq '.data.repository.pullRequest.reviewThreads.nodes | map(select(.isResolved == false))'

# 2. Reply to an inline thread (COMMENT_ID is the root comment databaseId)
gh api "repos/<owner>/<repo>/pulls/<N>/comments/${COMMENT_ID}/replies" -F body=@reply.md

# 3. Mark the thread resolved
gh api graphql -F threadId='<PRRT_...>' -f query='
mutation($threadId: ID!) {
  resolveReviewThread(input: { threadId: $threadId }) {
    thread { id isResolved }
  }
}'
```

### Pre-Publish Hygiene Checklist

Verify your generated JSON and Markdown before posting:
- Zero SaaS branding, external SVG/image URLs, AI attribution lines (`Co-Authored-By`, `Generated with`), model names, or robot emojis (`\U0001F916`).
- Every `path`, `start_line`, and `line` falls inside a real diff hunk of `HEAD_SHA` (`start_line < line` for ranges; omit `start_line`/`start_side` for single-line comments).
- Every `file:line` citation in comment bodies matches `git show "$HEAD_SHA:<path>"`.
