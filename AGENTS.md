# AGENTS.md

Repository guidelines for coding agents working on **CodeHare** (`aerosstube/codehare`).

## Project Scope

CodeHare packages a portable, model-agnostic **Agent Skill** (`skills/code-review/`) that reproduces a deep multi-stage code review pipeline locally on the user's own coding-agent subscription:

1. Deterministic file filtering and built-in language rules (`ocr`).
2. Review packets with the rules, every changed line, and the whole functions around it, and in later rounds only what is new (`skills/code-review/scripts/review_packet.py`).
3. Hybrid one-pass review (single reviewer for small diffs, parallel area reviewers for large multi-subsystem diffs) plus an independent critic for `Blocker` and `Major` findings.
4. Native GitHub PR publication and interactive thread-resolution templates (`skills/code-review/references/github-pr-templates.md`).

## Non-Negotiable Invariants

- **Portable and model-agnostic:** `skills/code-review/` must never contain hardcoded home paths (`/Users/...`, `/home/...`), specific LLM model names, vendor-specific harness flags, or private/employer hostnames.
- **Trustworthy packets:** `review_packet.py` must never lose a changed line or, with `--since`, a file that is new since the last review, must number lines as in the reviewed version, must say where it cut something out, and must use only the Python standard library and `git`.
- **Clean GitHub PR templates:** Every HTML tag block inside `references/github-pr-templates.md` must stay balanced, contain zero external SVG/image URLs, zero SaaS branding, and zero AI attribution trailers or robot emojis.

## Verification Before Pushing

Run the full test and hygiene suite before committing or opening a PR:

```sh
python3 -m py_compile skills/code-review/scripts/review_packet.py scripts/check-skill-hygiene.py tests/test_review_packet.py
python3 -m unittest discover -s tests -v
python3 scripts/check-skill-hygiene.py
sh -n scripts/check-git-conventions.sh scripts/install.sh .githooks/commit-msg .githooks/pre-push
```
