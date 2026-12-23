<h1 align="center">CodeHare</h1>

<p align="center">
  Local, model-agnostic code review skill for Claude Code, Codex, Gemini CLI, Cursor, and OpenCode.
</p>

<p align="center">
  <a href="#install"><strong>Install</strong></a> ·
  <a href="#usage">Usage</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#github-pr-reviews">GitHub PRs</a> ·
  <a href="LICENSE">MIT License</a>
</p>

CodeHare runs a multi-stage code review pipeline locally on your existing coding-agent subscription. Instead of feeding a raw `git diff` to a single prompt, it combines deterministic language rules, ready packets of changed functions, parallel reviewers, and an independent critic for serious findings, with zero paid SaaS bots and zero background processes.

It ships with `disable-model-invocation: true`, so it runs only when you explicitly invoke `/code-review`, and inherits whatever model and reasoning effort your agent is configured to use.

## Install

Clone the repository and install the skill together with `ocr`, the only engine it needs:

```sh
git clone https://github.com/aerosstube/codehare.git
cd codehare
./scripts/install.sh --agent claude --with-deps
```

`--with-deps` downloads the standalone `ocr` binary into `~/.local/bin` if it is missing and verifies its SHA-256 checksum. After setup, file selection, rules, and packets run completely offline.

Supported `--agent` targets are `claude`, `cursor`, `codex`, `gemini`, `opencode`, and `all`, or pass `--dest /custom/path`. Verify your setup anytime with `./scripts/install.sh --check`.

To install only the skill without bootstrapping dependencies:

```sh
npx skills add aerosstube/codehare
```

## Usage

```text
/code-review                  # Auto-detect dirty tree, feature branch, or HEAD commit
/code-review #42              # Review GitHub PR #42 and publish structured review + inline comments
/code-review #42              # Re-run after new commits or thread replies to verify and resolve threads
/code-review MR !17           # Review GitLab MR !17 and print structured report in chat
/code-review main..feature    # Review an explicit branch range
/code-review and fix          # Review, fix Blocker/Major findings, run checks, and re-verify
```

Add a `REVIEW.md` at your project root for domain checklists and invariants. CodeHare reads `REVIEW.md` with top priority, while your global agent rules handle personal model or effort preferences.

## How it works

```mermaid
flowchart TD
    A["Target: PR, MR, branch, or diff"] --> B["Read-only git archive snapshot"]
    B --> C["ocr: file filter + 71 rules"]
    C --> D["Packet: rules + changed lines + whole functions"]
    D --> E["One-pass review: single or parallel wave"]
    E --> F["Critic: Blocker and Major findings"]
    F --> G["GitHub PR review or chat report"]
```

- **Clean working tree.** Unchecked-out PRs, MRs, and branches unpack via `git archive` into a temporary snapshot, leaving your branch and uncommitted edits untouched.
- **Packets instead of whole files.** `review_packet.py` gives each reviewer the language rules for its files, every changed line with its line number, and the whole functions around it. Changed tests and documents are listed by name. Other code is opened only to answer a concrete question, which keeps the context small and every request cheap.
- **Hybrid execution.** Diffs up to ~15 files or inside one subsystem go to a single fresh reviewer. Large multi-subsystem PRs fan out across parallel area reviewers in one wave.
- **Later rounds read only what is new.** After the first review of a PR the packet has just the files whose change is not the same as last time. A rebase or a merge of `main` does not count as new.
- **One pass, then stop.** A review ends when every file is covered and every suspicion is confirmed or disproved. Nobody rereads the same code for a second round.
- **Critic for serious findings.** Each `Blocker` and `Major` goes to a clean read-only critic that sees the finding and the code but not the reviewer's reasoning. Real minor findings are no longer lost to a confidence score.
- **Nothing to index.** Code search is plain `rg`. Earlier versions required a call graph and a language server. On a 94-file PR the two saved no tokens and produced no findings of their own.

## GitHub PR reviews

Reviews publish directly under your own GitHub account via `gh api` using pure native Markdown and HTML with zero third-party banners, external SVGs, or AI footers.

- **Single updating summary.** One `Code Review Summary` comment patched in place on re-review, keeping `Architecture & Security risk`, `Walkthrough`, `Pre-merge checks`, and `Findings` neatly tucked inside collapsible drawers.
- **Structured review & multi-line anchors.** Severity-grouped `## Review comments` with clickable `#discussion_r<id>` links, `Prompt to fix all issues`, compact `Review info`, multi-line `start_line`..`line` anchors, and one-click `suggestion` blocks.
- **Interactive thread resolution.** Re-running `/code-review #N` fetches open threads and developer replies via GraphQL, verifies each against the latest `HEAD` with an `Analysis chain`, marks fixed threads `Resolved` with auto-linked `✅ Addressed in commit <sha7>`, withdraws disproved findings, and keeps incomplete fixes open.

## Reference

<details>
<summary>Local CLI dependencies</summary>

| Tool | Role | Manual install |
| :--- | :--- | :--- |
| [OpenCodeReview / `ocr`](https://github.com/alibaba/open-code-review) | Standalone Go binary with deterministic diff filtering and 71 built-in language rules | `./scripts/install.sh --deps-only` or `npm i -g @alibaba-group/open-code-review` |
| [ripgrep / `rg`](https://github.com/BurntSushi/ripgrep) | Code search, `grep` is the fallback | `brew install ripgrep` |
| [GitHub CLI / `gh`](https://cli.github.com/) & [GitLab CLI / `glab`](https://gitlab.com/gitlab-org/cli) | PR/MR metadata, inline reviews, and GraphQL thread resolution | `brew install gh` or `brew install glab` |

Requires `git` and Python 3.9+ for `review_packet.py`, which uses only the standard library.

</details>

<details>
<summary>Environment variables</summary>

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `CODEHARE_BIN_DIR` | `~/.local/bin` | Target directory for `install.sh --with-deps` |
| `OCR_BIN` | auto-discovered | Path to `ocr` used by `SKILL.md` |

</details>

<details>
<summary>Repository layout & local verification</summary>

```text
codehare/
├── skills/code-review/
│   ├── SKILL.md                        # 5-stage autonomous review pipeline
│   ├── references/github-pr-templates.md
│   └── scripts/review_packet.py        # Changed lines + whole functions, split into readable parts
├── scripts/
│   ├── install.sh                      # Skill installer & offline CLI bootstrap
│   ├── check-skill-hygiene.py          # Frontmatter, portability, and HTML checks
│   └── check-git-conventions.sh        # Conventional Commits validator
└── tests/test_review_packet.py         # Packet tests on throwaway git repositories
```

Run checks locally:

```sh
python3 -m py_compile skills/code-review/scripts/review_packet.py scripts/check-skill-hygiene.py tests/test_review_packet.py
python3 -m unittest discover -s tests -v
python3 scripts/check-skill-hygiene.py
sh -n scripts/check-git-conventions.sh scripts/install.sh .githooks/commit-msg .githooks/pre-push
./scripts/install.sh --check
```

</details>

## License

[MIT](LICENSE)
