#!/usr/bin/env python3
"""Static hygiene checks for the CodeHare skill package and GitHub PR templates."""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "code-review"
SKILL_MD = SKILL_DIR / "SKILL.md"
TEMPLATES_MD = SKILL_DIR / "references" / "github-pr-templates.md"
REVIEW_PACKET = SKILL_DIR / "scripts" / "review_packet.py"

PERSONAL_PATH_RE = re.compile(r"(?:/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+)")
BANNED_TEMPLATE_RE = re.compile(
    r"coderabbit|co-authored-by|claude|anthropic|gemini|chatgpt|copilot|generated with|\U0001F916",
    re.IGNORECASE,
)
HARDCODED_MODEL_RE = re.compile(
    r"\b(?:gemini-4-neon|gemini-helium|claude-opus|gpt-5|antigravity|sa-yanin|bingo-boom|sporthub|mirix-software)\b",
    re.IGNORECASE,
)
ZSH_MODIFIER_RE = re.compile(r"\$[A-Za-z_]\w*:[A-Za-z<]")  # zsh takes the `:c` of `$REV:crates/a.rs` for a modifier, even inside quotes


def check_frontmatter(errors: list[str]) -> None:
    text = SKILL_MD.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        errors.append("skills/code-review/SKILL.md: missing YAML frontmatter")
        return
    fm = m.group(1)
    name_m = re.search(r"^name:\s*(\S+)\s*$", fm, re.MULTILINE)
    if not name_m or name_m.group(1) != SKILL_DIR.name:
        errors.append(f"SKILL.md frontmatter name must match folder name '{SKILL_DIR.name}'")
    if not re.search(r"^description:\s*.+", fm, re.MULTILINE):
        errors.append("SKILL.md frontmatter missing description")
    if not re.search(r"^disable-model-invocation:\s*true\s*$", fm, re.MULTILINE):
        errors.append("SKILL.md frontmatter should keep disable-model-invocation: true")


def check_portability(errors: list[str]) -> None:
    for path in [SKILL_MD, TEMPLATES_MD, REVIEW_PACKET]:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT)
        for hit in PERSONAL_PATH_RE.findall(text):
            errors.append(f"{rel}: hardcoded personal path '{hit}'")
        for hit in HARDCODED_MODEL_RE.findall(text):
            errors.append(f"{rel}: hardcoded model/private reference '{hit}'")
        for hit in ZSH_MODIFIER_RE.findall(text):
            errors.append(f"{rel}: '{hit}' breaks in zsh, put the name into braces")
        if "\U0001F916" in text:
            errors.append(f"{rel}: contains disallowed robot emoji")


def check_templates(errors: list[str]) -> None:
    text = TEMPLATES_MD.read_text(encoding="utf-8")
    blocks = re.findall(r"````markdown\n(.*?)\n````", text, re.DOTALL)
    if len(blocks) < 6:
        errors.append(f"github-pr-templates.md: expected at least 6 template blocks, found {len(blocks)}")
        return
    tags = ["details", "summary", "dl", "dd", "h6", "ol", "li", "strong", "code", "a"]
    for idx, block in enumerate(blocks, 1):
        for tag in tags:
            opens = len(re.findall(rf"<{tag}\b", block))
            closes = len(re.findall(rf"</{tag}>", block))
            if opens != closes:
                errors.append(f"github-pr-templates.md block {idx}: unbalanced <{tag}> ({opens} open vs {closes} close)")
        banned = BANNED_TEMPLATE_RE.findall(block)
        if banned:
            errors.append(f"github-pr-templates.md block {idx}: disallowed branding/attribution token(s): {banned}")


def main() -> int:
    errors: list[str] = []
    check_frontmatter(errors)
    check_portability(errors)
    check_templates(errors)
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("OK: skill frontmatter, portability, and all GitHub PR template blocks passed hygiene checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
