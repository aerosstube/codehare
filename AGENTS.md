# AGENTS.md

Repository guidelines for coding agents working on **CodeHare** (`aerosstube/codehare`).

## Project Scope

CodeHare packages a portable, model-agnostic **Agent Skill** (`skills/code-review/`) that reproduces a deep multi-stage code review pipeline locally on the user's own coding-agent subscription:

1. Deterministic file filtering and built-in language rules (`ocr`).
2. Local AST/call-graph indexing (`codebase-memory-mcp cli`).
3. On-demand, slot-limited LSP symbol and reference queries (`skills/code-review/scripts/serena_cli.py`).
4. Hybrid review execution (single pass for small diffs, parallel area reviewers for large multi-subsystem diffs) plus an independent falsification-first critic.
5. Native GitHub PR publication and interactive thread-resolution templates (`skills/code-review/references/github-pr-templates.md`).

## Non-Negotiable Invariants

- **Portable and model-agnostic:** `skills/code-review/` must never contain hardcoded home paths (`/Users/...`, `/home/...`), specific LLM model names, vendor-specific harness flags, or private/employer hostnames.
- **On-demand resource hygiene:** `serena_cli.py` must enforce a machine-wide concurrency cap (`--slots`, default 2), drain `stderr` to a temporary file rather than an unread pipe (preventing 64 KB pipe deadlocks), and terminate its entire process group cleanly on exit or timeout.
- **Clean GitHub PR templates:** Every HTML tag block inside `references/github-pr-templates.md` must stay balanced, contain zero external SVG/image URLs, zero SaaS branding, and zero AI attribution trailers or robot emojis.

## Verification Before Pushing

Run the full test and hygiene suite before committing or opening a PR:

```sh
python3 -m py_compile skills/code-review/scripts/serena_cli.py scripts/check-skill-hygiene.py tests/test_serena_cli.py
python3 -m unittest discover -s tests -v
python3 scripts/check-skill-hygiene.py
sh -n scripts/check-git-conventions.sh scripts/install.sh .githooks/commit-msg .githooks/pre-push
```
