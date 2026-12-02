"""Agent Skills runtime — provided by the AI Agent Deployment Accelerator. Do not edit by hand.

Skills live in ./skills/<skill-name>/SKILL.md (plus optional reference files). They are loaded on demand:
only each skill's name and description go into the system prompt; the agent calls `load_skill` to read
a skill's full instructions or one of its reference files when the skill is relevant.

Usage in the agent:
    from .skills_runtime import SKILL_TOOLS, skills_catalog_prompt
    system_prompt = settings.system_prompt + skills_catalog_prompt()
    tools = [*other_tools, *SKILL_TOOLS]
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

from langchain_core.tools import BaseTool, tool

SKILLS_DIR = Path(os.getenv("SKILLS_DIR") or Path(__file__).resolve().parent.parent / "skills")
MAX_CHARS = 20_000
_FRONTMATTER = re.compile(r"^﻿?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", re.DOTALL)


def _meta(text: str) -> Dict[str, str]:
    match = _FRONTMATTER.match(text)
    meta: Dict[str, str] = {}
    for line in (match.group(1).splitlines() if match else []):
        kv = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if kv:
            meta[kv.group(1)] = kv.group(2).strip().strip("\"'")
    return meta


@lru_cache(maxsize=1)
def available_skills() -> Dict[str, Dict[str, object]]:
    """name -> {description, dir, files} for every skill folder that has a SKILL.md."""
    skills: Dict[str, Dict[str, object]] = {}
    if not SKILLS_DIR.is_dir():
        return skills
    for skill_md in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        meta = _meta(skill_md.read_text(encoding="utf-8"))
        name = meta.get("name") or skill_md.parent.name
        files = sorted(p.relative_to(skill_md.parent).as_posix() for p in skill_md.parent.rglob("*") if p.is_file())
        skills[name] = {"description": meta.get("description", ""), "dir": skill_md.parent.resolve(), "files": files}
    return skills


def skills_catalog_prompt() -> str:
    """Text appended to the system prompt: the list of skills the agent can load."""
    skills = available_skills()
    if not skills:
        return ""
    lines = "\n".join(f"- {name}: {info['description']}" for name, info in skills.items())
    return (
        "\n\n## Skills\n"
        "You have the following skills. When a request matches a skill's description, call the `load_skill` tool "
        "with its name BEFORE answering and follow the loaded instructions. A skill may reference extra files; "
        "load them with `load_skill(name, file)` only when needed.\n" + lines
    )


@tool
def load_skill(name: str, file: str = "SKILL.md") -> str:
    """Load a skill's full instructions (SKILL.md) or one of its reference files by skill name.
    Call this when a user request matches one of the skills listed in your instructions."""
    skills = available_skills()
    info = skills.get(name.strip())
    if info is None:
        return f"Unknown skill '{name}'. Available skills: {', '.join(skills) or 'none'}."
    base: Path = info["dir"]  # type: ignore[assignment]
    target = (base / file.strip().lstrip("/\\")).resolve()
    if base != target and base not in target.parents:
        return "Rejected: the file must be inside the skill folder."
    if not target.is_file():
        return f"File '{file}' not found in skill '{name}'. Files: {', '.join(info['files'])}."  # type: ignore[arg-type]
    text = target.read_text(encoding="utf-8")
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n…[truncated]"
    others = [f for f in info["files"] if f != file]  # type: ignore[union-attr]
    footer = f"\n\n(Other files in this skill: {', '.join(others)})" if others and file == "SKILL.md" else ""
    return text + footer


SKILL_TOOLS: List[BaseTool] = [load_skill]
