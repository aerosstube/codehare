# CodeHare

Local, model-agnostic AI code review skill that brings **call-graph analysis**, **on-demand LSP symbol verification**, **hybrid multi-agent review**, an **independent falsification critic**, and **structured GitHub PR publishing** to your existing coding-agent subscription. Works across Claude Code, Codex CLI, Gemini CLI, Cursor, OpenCode, and any Agent Skills-compatible harness with zero paid SaaS bots and zero idle background MCP servers.

## Architecture

Most DIY review prompts only feed `git diff` to a single LLM pass. CodeHare wires five verification layers together so findings are grounded in real callers, real types, and adversarial self-checking.

```mermaid
flowchart LR
    T["Target\nPR, MR, branch, or diff"] --> S0["Step 0-1\nRead-only git archive snapshot\nZero checkout, clean working tree"]
    S0 --> OCR["Step 2\nocr delegate preview + rule\n71 built-in language rules + repo REVIEW.md"]
    OCR --> CTX["Step 3\nContext & Review\ncodebase-memory call graph +\nserena_cli.py slot-limited LSP"]
    CTX --> CRIT["Step 4\nIndependent Falsification Critic\nAsymmetric boundary, confidence >= 80"]
    CRIT --> PUB["Step 5\nNative GitHub PR Review\nor Structured Chat Report"]
```

### Key Properties

- **Model- and harness-agnostic:** Never hardcodes a vendor or LLM model name. Inherits whatever model and reasoning effort your harness or personal agent rules configure.
- **Explicit-only activation:** Ships with `disable-model-invocation: true`, so it runs only when you invoke `/code-review` and never hijacks normal coding sessions.
- **100% local and offline after install:** Once installed with `./scripts/install.sh --with-deps`, `ocr`, `codebase-memory-mcp`, and `serena` all run from local binaries with zero runtime calls to GitHub or PyPI. Only `gh` or `glab` touches the network when fetching or publishing PR/MR data.
- **Zero permanent MCP overhead:** `codebase-memory-mcp cli` runs per query and `serena_cli.py` spins up Serena's LSP only for the duration of a `batch` call. It enforces a machine-wide concurrency cap of `--slots 2` by default to prevent 20+ GB RAM spikes from parallel language servers, drains `stderr` to a temporary file to prevent 64 KB pipe deadlocks, and terminates its entire process group on exit.
- **Zero working-tree mutation:** Unchecked-out GitHub PRs, GitLab MRs, and branches are unpacked into a temporary snapshot via `git archive` so your uncommitted edits stay untouched. Local helper files `.serena/`, `.opencodereview/`, and `.cbmignore` are hidden in `.git/info/exclude` without touching `.gitignore`.
- **Hybrid execution:** Small, focused diffs up to ~15 files or within a single subsystem run in one pass without a subagent swarm. Large multi-subsystem PRs fan out across parallel area reviewers in one wave.
- **Falsification-first critic:** For 3+ candidates or 5+ files, an independent read-only critic receives only the raw diff, candidate findings, and graph/LSP tools without the reviewer's reasoning trace, silently dropping anything below 80 confidence or already enforced by linters.
- **Native GitHub PR UI & interactive thread loop:** Publishes cleanly under your own GitHub account via `gh api` with zero third-party SaaS branding, external SVG assets, or AI footers.
  - Single updating `Code Review Summary` patched in place on re-review, with nested `<details>` and `<dl><dd>` drawers for `Architecture & Security risk`, `Walkthrough`, `Pre-merge checks`, and `Findings`.
  - `## Review comments` PR Review body with collapsible severity groups, clickable `#discussion_r<id>` links, `Prompt to fix all issues`, and compact `<h6>` `Review info`.
  - Multi-line anchored inline comments using `start_line`/`start_side` and `line`/`side` inside one hunk, never a single-line anchor on a block header, paired with one-click ```` ```suggestion ```` blocks or collapsed `Proposed fix` and `Prompt to fix issue`.
  - Re-review thread resolution that fetches open review threads and developer replies via GraphQL, verifies each against the fresh `HEAD` with an `Analysis chain`, replies with auto-linked `✅ Addressed in commit <sha7>` or withdraws disproved findings, resolves confirmed threads via `resolveReviewThread`, and leaves incomplete fixes open.

## Installation

### One-command setup with all local tools

Clone CodeHare and install both the skill and all three offline CLI engines in one step.

```sh
git clone https://github.com/aerosstube/codehare.git
cd codehare
./scripts/install.sh --agent claude --with-deps
```

`--with-deps` verifies SHA-256 checksums and installs only what is missing into `~/.local/bin`: standalone `ocr` with 71 built-in language and config rule sets, standalone `codebase-memory-mcp`, and a local `serena` tool via `uv tool install`. Check your environment at any time with `./scripts/install.sh --check`.

Supported `--agent` targets are `claude`, `cursor`, `codex`, `gemini`, `opencode`, and `all`, or pass `--dest /custom/path`. By default `install.sh` creates a symlink so `git pull` keeps your skill up to date; pass `--copy` to copy files instead.

### Skill only via `skills` CLI

```sh
npx skills add aerosstube/codehare
```

If you install only the skill, make sure the local tools below are installed once on your machine.

## Local CLI Dependencies

| Tool | Role | Manual Install |
| :--- | :--- | :--- |
| [OpenCodeReview / `ocr`](https://github.com/alibaba/open-code-review) | Standalone Go binary providing deterministic diff filtering and 71 built-in language & config rule sets in offline `delegate` mode | `./scripts/install.sh --deps-only` or `npm i -g @alibaba-group/open-code-review` |
| [codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) | Local AST & call-graph indexer across 60+ languages via the `cli` subcommand | `./scripts/install.sh --deps-only` or download release into `~/.local/bin` |
| [Serena](https://github.com/oraios/serena) via [uv](https://docs.astral.sh/uv/) | Local LSP bridge queried on demand by `serena_cli.py` | `uv tool install --from git+https://github.com/oraios/serena serena-agent` |
| [GitHub CLI / `gh`](https://cli.github.com/) & [GitLab CLI / `glab`](https://gitlab.com/gitlab-org/cli) | PR/MR metadata, inline reviews, and GraphQL thread resolution | `brew install gh` or `brew install glab` |

Installing `serena` once with `uv tool install` puts the `serena` binary into `~/.local/bin/serena` so `serena_cli.py` runs completely offline without invoking `uvx` against GitHub on every call. Python 3.10+ is required for `serena_cli.py`, using only the standard library with zero pip dependencies.

## Usage

Invoke the skill explicitly inside any repository.

```text
/code-review                  # Auto-detect: dirty tree, feature branch vs main, or HEAD commit
/code-review #42              # Review GitHub PR #42 and publish structured review + inline comments
/code-review #42              # Re-run after new commits or thread replies to verify & resolve threads
/code-review MR !17           # Review GitLab MR !17 and output structured report in chat
/code-review main..feature    # Review an explicit branch range
/code-review and fix          # Review, fix Blocker/Major findings, run checks, and re-verify
```

### Layering Repo and Personal Rules

CodeHare intentionally stays generic and model-agnostic.

- **Repository rules:** Add a `REVIEW.md` or `AGENTS.md` at the root of your project to define domain checklists, invariants, and verification commands. CodeHare automatically reads `REVIEW.md` with top priority.
- **Personal model and workflow preferences:** Put preferred reviewer or critic models, effort levels, or private host conventions in your global agent rules such as `~/.claude/CLAUDE.md` or `~/.gemini/AGENTS.md`. They layer cleanly on top without polluting the shared skill.

## Configuration

Environment variables for `serena_cli.py`, `install.sh`, and `SKILL.md`:

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `SERENA_SLOTS` | `2` | Machine-wide maximum number of concurrent Serena LSP processes |
| `SERENA_SLOT_DIR` | `<tmpdir>/code-review/serena-slots` | Directory holding `flock` slot lock files |
| `SERENA_BIN` | auto-discovered | Direct path to a pre-installed `serena` binary, skipping `uvx` |
| `SERENA_UVX_BIN` | auto-discovered | Fallback path to `uvx` binary when `serena` is not installed locally |
| `SERENA_PACKAGE` | `git+https://github.com/oraios/serena` | Package spec used by `install.sh` and `uvx` fallback |
| `CODEHARE_BIN_DIR` | `~/.local/bin` | Target directory for standalone binaries installed by `install.sh --with-deps` |
| `OCR_BIN` / `CBM_BIN` / `SERENA_CLI` | auto-discovered | Optional path overrides used by `SKILL.md` |

## Repository Structure

```text
codehare/
├── skills/
│   └── code-review/
│       ├── SKILL.md                          # 5-stage autonomous review pipeline
│       ├── references/
│       │   └── github-pr-templates.md        # Native GitHub PR Markdown/HTML templates & gh api recipes
│       └── scripts/
│           └── serena_cli.py                 # Slot-limited, leak-free on-demand Serena LSP runner
├── scripts/
│   ├── install.sh                            # Cross-agent skill installer & local CLI dependency bootstrap
│   ├── check-skill-hygiene.py                # Validates frontmatter, portability, and HTML template balance
│   └── check-git-conventions.sh              # Enforces Conventional Commits and clean commit trailers
├── tests/
│   └── test_serena_cli.py                    # Mock MCP tests for batching, slots, stderr draining, and cleanup
└── .github/
    ├── PULL_REQUEST_TEMPLATE.md              # Evidence-based PR template
    ├── CODEOWNERS
    └── workflows/ci.yml                      # Cross-platform CI on Ubuntu and macOS
```

## Development & Verification

```sh
python3 -m py_compile skills/code-review/scripts/serena_cli.py scripts/check-skill-hygiene.py tests/test_serena_cli.py
python3 -m unittest discover -s tests -v
python3 scripts/check-skill-hygiene.py
sh -n scripts/check-git-conventions.sh scripts/install.sh .githooks/commit-msg .githooks/pre-push
./scripts/install.sh --check
```

## License

[MIT](LICENSE)
