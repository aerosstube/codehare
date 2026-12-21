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

CodeHare runs a multi-stage code review pipeline locally on your existing coding-agent subscription. Instead of feeding a raw `git diff` to a single prompt, it pairs deterministic language rules, a local AST call graph, an on-demand LSP bridge, and an independent falsification critic, with zero paid SaaS bots and zero idle background MCP servers.

It ships with `disable-model-invocation: true`, so it runs only when you explicitly invoke `/code-review`, and inherits whatever model and reasoning effort your agent is configured to use.

## Install

Clone the repository and install both the skill and all three offline CLI engines in one command:

```sh
git clone https://github.com/aerosstube/codehare.git
cd codehare
./scripts/install.sh --agent claude --with-deps
```

`--with-deps` verifies SHA-256 checksums and installs only missing binaries into `~/.local/bin`: standalone `ocr`, standalone `codebase-memory-mcp`, and local `serena` via `uv tool install`. After setup, every analysis engine runs completely offline with zero runtime requests to GitHub or PyPI.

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
    B --> D["codebase-memory: AST call graph"]
    B --> E["serena_cli.py: slot-limited LSP"]
    C --> F["Hybrid review: single pass or parallel wave"]
    D --> F
    E --> F
    F --> G["Independent critic: falsification, score >= 80"]
    G --> H["GitHub PR review or chat report"]
```

- **Clean working tree.** Unchecked-out PRs, MRs, and branches unpack via `git archive` into a temporary snapshot, leaving your branch and uncommitted edits untouched.
- **Zero idle RAM.** `codebase-memory-mcp cli` answers per query and `serena_cli.py` launches LSPs only for the duration of a `batch` call, capped at `--slots 2` machine-wide with full process-group teardown on exit.
- **Hybrid execution.** Diffs up to ~15 files or inside one subsystem run in a single pass. Large multi-subsystem PRs fan out across parallel area reviewers in one wave.
- **Falsification-first critic.** On 5+ files or 3+ findings, a clean read-only critic sees only the raw diff, candidate list, and graph/LSP tools without the reviewer's reasoning trace, dropping anything below 80 confidence or already enforced by linters.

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
| [codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) | Fast local AST & call-graph indexer across 60+ languages | `./scripts/install.sh --deps-only` |
| [Serena](https://github.com/oraios/serena) via [uv](https://docs.astral.sh/uv/) | On-demand LSP bridge driven by `serena_cli.py` | `uv tool install --from git+https://github.com/oraios/serena serena-agent` |
| [GitHub CLI / `gh`](https://cli.github.com/) & [GitLab CLI / `glab`](https://gitlab.com/gitlab-org/cli) | PR/MR metadata, inline reviews, and GraphQL thread resolution | `brew install gh` or `brew install glab` |

Requires Python 3.10+ for `serena_cli.py` using only the standard library.

</details>

<details>
<summary>Environment variables</summary>

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `SERENA_SLOTS` | `2` | Machine-wide maximum concurrent Serena LSP processes |
| `SERENA_SLOT_DIR` | `<tmpdir>/code-review/serena-slots` | Directory for `flock` slot locks |
| `SERENA_BIN` | auto-discovered | Direct path to a local `serena` binary, skipping `uvx` |
| `SERENA_UVX_BIN` | auto-discovered | Fallback `uvx` path when `serena` is not installed locally |
| `SERENA_PACKAGE` | `git+https://github.com/oraios/serena` | Package spec for `install.sh` and `uvx` fallback |
| `CODEHARE_BIN_DIR` | `~/.local/bin` | Target directory for `install.sh --with-deps` |
| `OCR_BIN` / `CBM_BIN` / `SERENA_CLI` | auto-discovered | Path overrides used by `SKILL.md` |

</details>

<details>
<summary>Repository layout & local verification</summary>

```text
codehare/
├── skills/code-review/
│   ├── SKILL.md                        # 5-stage autonomous review pipeline
│   ├── references/github-pr-templates.md
│   └── scripts/serena_cli.py           # Slot-limited on-demand Serena LSP runner
├── scripts/
│   ├── install.sh                      # Skill installer & offline CLI bootstrap
│   ├── check-skill-hygiene.py          # Frontmatter, portability, and HTML checks
│   └── check-git-conventions.sh        # Conventional Commits validator
└── tests/test_serena_cli.py            # Mock MCP tests for batching, slots, stderr, cleanup
```

Run checks locally:

```sh
python3 -m py_compile skills/code-review/scripts/serena_cli.py scripts/check-skill-hygiene.py tests/test_serena_cli.py
python3 -m unittest discover -s tests -v
python3 scripts/check-skill-hygiene.py
sh -n scripts/check-git-conventions.sh scripts/install.sh .githooks/commit-msg .githooks/pre-push
./scripts/install.sh --check
```

</details>

## License

[MIT](LICENSE)
