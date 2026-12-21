# CodeHare

Local, model-agnostic AI code review skill that brings **call-graph analysis**, **on-demand LSP symbol verification**, **hybrid multi-agent review**, an **independent falsification critic**, and **structured GitHub PR publishing** to your existing coding-agent subscription (Claude Code, Codex CLI, Gemini CLI, Cursor, OpenCode, and any Agent Skills-compatible harness) — with zero paid SaaS bots and zero idle background MCP servers.

## Architecture

Most DIY review prompts only feed `git diff` to a single LLM pass. CodeHare wires five verification layers together so findings are grounded in real callers, real types, and adversarial self-checking:

```mermaid
flowchart LR
    T["Target\n(PR / MR / branch / diff)"] --> S0["Step 0-1\nRead-only git archive snapshot\n(zero checkout, clean working tree)"]
    S0 --> OCR["Step 2\nocr delegate preview + rule\n(deterministic filter + repo REVIEW.md)"]
    OCR --> CTX["Step 3\nContext & Review\ncodebase-memory call graph +\nserena_cli.py slot-limited LSP"]
    CTX --> CRIT["Step 4\nIndependent Falsification Critic\n(asymmetric boundary, confidence >= 80)"]
    CRIT --> PUB["Step 5\nNative GitHub PR Review\nor Structured Chat Report"]
```

### Key Properties

- **Model- and harness-agnostic:** Never hardcodes a vendor or LLM model name. Inherits whatever model and reasoning effort your harness or personal agent rules configure.
- **Explicit-only activation:** Ships with `disable-model-invocation: true`, so it runs only when you invoke `/code-review` (never hijacks normal coding sessions).
- **Zero permanent MCP overhead:** `codebase-memory-mcp cli` runs per query and `serena_cli.py` spins up Serena's LSP only for the duration of a `batch` call, enforces a machine-wide concurrency cap (`--slots 2` by default, preventing 20+ GB RAM spikes from parallel language servers), drains `stderr` to a temporary file (preventing 64 KB pipe deadlocks), and kills its entire process group on exit.
- **Zero working-tree mutation:** Unchecked-out GitHub PRs, GitLab MRs, and branches are unpacked into a temporary snapshot via `git archive` so your uncommitted edits stay untouched. Local helper configs (`.serena/`, `.opencodereview/`, `.cbmignore`) are hidden in `.git/info/exclude`, never modifying `.gitignore`.
- **Hybrid execution:** Small, focused diffs (up to ~15 files or a single subsystem) run in one pass without a subagent swarm. Large multi-subsystem PRs fan out across parallel area reviewers in one wave.
- **Falsification-first critic:** For 3+ candidates or 5+ files, an independent read-only critic receives only the raw diff, candidate findings, and graph/LSP tools — without the reviewer's reasoning trace — and silently drops anything below 80 confidence or already enforced by linters.
- **Native GitHub PR UI & interactive thread loop:** Publishes cleanly under your own GitHub account via `gh api` with zero third-party SaaS branding, external SVG assets, or AI footers:
  - Single updating `Code Review Summary` (`PATCH` in place on re-review) with nested `<details>` + `<dl><dd>` drawers (`Architecture & Security risk`, `Walkthrough`, `Pre-merge checks`, `Findings`).
  - `## Review comments` PR Review body with collapsible severity groups, clickable `#discussion_r<id>` links, `Prompt to fix all issues`, and compact `<h6>` `Review info`.
  - Multi-line anchored inline comments (`start_line`/`start_side` + `line`/`side` inside one hunk; never a single-line anchor on a block header) with one-click ```` ```suggestion ```` blocks or collapsed `Proposed fix` + `Prompt to fix issue`.
  - Re-review thread resolution: fetches open review threads and developer replies via GraphQL, verifies each against the fresh `HEAD` with an `Analysis chain`, replies with auto-linked `✅ Addressed in commit <sha7>` or withdraws disproved findings, resolves confirmed threads via `resolveReviewThread`, and leaves incomplete fixes open.

## Prerequisites

CodeHare runs on top of your existing coding agent plus four lightweight local CLI tools:

| Tool | Role | Install |
| :--- | :--- | :--- |
| [OpenCodeReview (`ocr`)](https://github.com/alibaba/opencodereview) | Deterministic file filtering & built-in language rules (`delegate` mode, no extra API key) | `npm i -g opencodereview` |
| [codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) | Fast local AST & call-graph indexing (`cli` subcommand) | Install binary into `~/.local/bin` or `PATH` |
| [uv](https://docs.astral.sh/uv/) / [Serena](https://github.com/oraios/serena) | On-demand LSP symbol & reference queries via `serena_cli.py` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` (Serena is fetched on demand via `uvx`, or install `serena` directly) |
| [GitHub CLI (`gh`)](https://cli.github.com/) / [GitLab CLI (`glab`)](https://gitlab.com/gitlab-org/cli) | PR/MR metadata, inline reviews, and GraphQL thread resolution | `brew install gh` / `brew install glab` |

Python 3.10+ is required for `serena_cli.py` (standard library only, zero pip dependencies).

## Installation

### Via `skills` CLI (recommended)

```sh
npx skills add aerosstube/codehare
```

### Via local checkout + `install.sh`

```sh
git clone https://github.com/aerosstube/codehare.git
cd codehare
./scripts/install.sh --agent claude
```

Supported `--agent` targets: `claude`, `cursor`, `codex`, `gemini`, `opencode`, `all` (or `--dest /custom/path`). By default `install.sh` creates a symlink so `git pull` keeps your skill up to date; pass `--copy` to copy files instead.

## Usage

Invoke the skill explicitly inside any repository:

```text
/code-review                  # Auto-detect: dirty tree, feature branch vs main, or HEAD commit
/code-review #42              # Review GitHub PR #42 and publish structured review + inline comments
/code-review #42              # Re-run after new commits or thread replies to verify & resolve threads
/code-review MR !17           # Review GitLab MR !17 (outputs structured report in chat)
/code-review main..feature    # Review an explicit branch range
/code-review and fix          # Review, fix Blocker/Major findings, run checks, and re-verify
```

### Layering Repo and Personal Rules

CodeHare intentionally stays generic and model-agnostic:

- **Repository rules:** Add a `REVIEW.md` (and/or `AGENTS.md`) at the root of your project to define domain checklists, invariants, and verification commands. CodeHare automatically reads `REVIEW.md` with top priority.
- **Personal model/workflow preferences:** Put preferred reviewer/critic models, effort levels, or private host conventions in your global agent rules (e.g. `~/.claude/CLAUDE.md` or `~/.gemini/AGENTS.md`) — they layer cleanly on top of this skill without polluting the shared skill.

## Configuration (`serena_cli.py`)

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `SERENA_SLOTS` | `2` | Machine-wide maximum number of concurrent Serena LSP processes |
| `SERENA_SLOT_DIR` | `<tmpdir>/code-review/serena-slots` | Directory holding `flock` slot lock files |
| `SERENA_BIN` | auto-discovered | Direct path to a pre-installed `serena` binary (skips `uvx`) |
| `SERENA_UVX_BIN` | auto-discovered | Path to `uvx` binary |
| `SERENA_PACKAGE` | `git+https://github.com/oraios/serena` | Package spec passed to `uvx --from` |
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
│   ├── install.sh                            # Cross-agent skill installer (symlink or copy)
│   ├── check-skill-hygiene.py                # Validates frontmatter, portability, and HTML template balance
│   └── check-git-conventions.sh              # Enforces Conventional Commits and clean commit trailers
├── tests/
│   └── test_serena_cli.py                    # Mock MCP tests for batching, slots, stderr draining, and cleanup
└── .github/
    ├── PULL_REQUEST_TEMPLATE.md              # Evidence-based PR template
    ├── CODEOWNERS
    └── workflows/ci.yml                      # Cross-platform CI (Ubuntu + macOS)
```

## Development & Verification

```sh
python3 -m py_compile skills/code-review/scripts/serena_cli.py scripts/check-skill-hygiene.py tests/test_serena_cli.py
python3 -m unittest discover -s tests -v
python3 scripts/check-skill-hygiene.py
sh -n scripts/check-git-conventions.sh scripts/install.sh .githooks/commit-msg .githooks/pre-push
```

## License

[MIT](LICENSE)
