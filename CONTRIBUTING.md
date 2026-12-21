# Contributing to CodeHare

Thank you for contributing to **CodeHare**. To keep the repository clean, auditable, and portable across coding agents, all contributions follow **Conventional Commits**, structured branch names, evidence-based PR descriptions, and automated hygiene checks.

## Local Setup

Enable the repository Git hooks once after cloning:

```sh
git config core.hooksPath .githooks
```

This activates:

- `commit-msg` - validates commit headers against Conventional Commits v1.0.0 and blocks disallowed trailers.
- `pre-push` - validates branch names before pushing.

## Branch Naming

Use lowercase `<type>/<short-kebab-description>`:

```text
feat/gitlab-thread-resolution
fix/serena-slot-timeout
docs/codex-install-guide
```

Allowed prefixes: `feat/`, `fix/`, `docs/`, `style/`, `refactor/`, `perf/`, `test/`, `build/`, `ci/`, `chore/`, `revert/`, `hotfix/`, `release/`.

## Commit Messages

Every commit message and PR title follows [Conventional Commits v1.0.0](https://www.conventionalcommits.org/):

```text
<type>(<optional-scope>): <imperative lowercase description>
```

Suggested scopes: `skill`, `templates`, `serena`, `installer`, `tests`, `ci`, `docs`.

Prefer small, logical commits (one per cohesive change) rather than a single giant commit.

## Design Rules

- **Model-agnostic and harness-agnostic:** Never hardcode vendor names, specific LLM model names, personal home paths, or private repository hosts into `skills/code-review/`.
- **Zero SaaS branding:** Keep all GitHub PR templates pure native Markdown and HTML with zero external image/SVG assets or attribution footers.
- **No silent regressions:** Run both checks locally before opening a PR:

```sh
python3 -m unittest discover -s tests -v
python3 scripts/check-skill-hygiene.py
```
