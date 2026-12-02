"""Agent Skills: parsing, validation, built-in library and uploaded-skill store.

A skill follows the Agent Skills layout — a folder with a SKILL.md whose YAML frontmatter has `name` and
`description`, plus optional reference files. Skills are instructions only: scripts and other executable
files are rejected, so nothing from an uploaded skill can run inside a generated agent.
"""
from __future__ import annotations

import io
import re
import stat
import threading
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional

LIBRARY_DIR = Path(__file__).parent / "skills_library"

ALLOWED_EXTENSIONS = {".md", ".txt", ".json", ".csv", ".yaml", ".yml"}
IGNORED_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
MAX_UPLOAD_BYTES = 1_000_000          # compressed upload size
MAX_TOTAL_BYTES = 1_000_000           # uncompressed size of all files in one skill
MAX_FILE_BYTES = 256_000
MAX_FILES = 25
MAX_SKILLS_PER_AGENT = 20

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class SkillError(ValueError):
    """Raised for any invalid skill upload; the message is safe to show to users."""


@dataclass
class Skill:
    id: str
    name: str
    description: str
    source: str                      # "builtin" | "uploaded"
    files: Dict[str, str]            # relative path -> UTF-8 text; always contains "SKILL.md"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def summary(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "source": self.source,
            "files": sorted(self.files),
            "size_bytes": sum(len(c.encode("utf-8")) for c in self.files.values()),
            "created_at": self.created_at,
        }


# ---------------------------------------------------------------- parsing
def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Minimal frontmatter reader for the keys we need (top-level `key: value` lines).
    Nested/other keys (license, allowed-tools, metadata) are tolerated and ignored."""
    text = text.lstrip("﻿")
    match = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)(.*)$", text, re.DOTALL)
    if not match:
        raise SkillError("SKILL.md must start with YAML frontmatter between '---' lines (name and description).")
    meta: dict = {}
    for line in match.group(1).splitlines():
        kv = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$", line)
        if kv and not line[0].isspace():
            value = kv.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            meta[kv.group(1)] = value
    return meta, match.group(2)


def _validate_skill_md(text: str) -> tuple[str, str]:
    meta, body = parse_frontmatter(text)
    name, description = meta.get("name", "").strip(), meta.get("description", "").strip()
    if not name or not description:
        raise SkillError("SKILL.md frontmatter needs both 'name' and 'description'.")
    if len(name) > 64 or not NAME_RE.match(name):
        raise SkillError("Skill name must be lowercase letters, digits and single hyphens (max 64 characters).")
    if len(description) > 1024:
        raise SkillError("Skill description must be at most 1024 characters.")
    if "<" in description or ">" in description:
        raise SkillError("Skill description cannot contain angle brackets.")
    if not body.strip():
        raise SkillError("SKILL.md has no instructions after the frontmatter.")
    return name, description


def _check_path(path: str) -> str:
    if "\\" in path or path.startswith("/") or not path:
        raise SkillError(f"Invalid file path in skill: '{path}'.")
    parts = PurePosixPath(path).parts
    if any(p in {".", ".."} or not SEGMENT_RE.match(p) for p in parts):
        raise SkillError(f"Invalid file path in skill: '{path}'. Use letters, digits, '.', '-' and '_' only.")
    return "/".join(parts)


def _validate_files(files: Dict[str, bytes]) -> Dict[str, str]:
    disallowed = sorted(p for p in files if PurePosixPath(p).suffix.lower() not in ALLOWED_EXTENSIONS)
    if disallowed:
        raise SkillError(
            "Skills may contain instructions and reference files only "
            f"({', '.join(sorted(ALLOWED_EXTENSIONS))}). Scripts and other files are not allowed: "
            + ", ".join(disallowed[:5]) + ("…" if len(disallowed) > 5 else "")
        )
    if len(files) > MAX_FILES:
        raise SkillError(f"A skill can contain at most {MAX_FILES} files.")
    if sum(len(b) for b in files.values()) > MAX_TOTAL_BYTES:
        raise SkillError("Skill is too large (max 1 MB of text).")
    decoded: Dict[str, str] = {}
    for path, data in files.items():
        if len(data) > MAX_FILE_BYTES:
            raise SkillError(f"'{path}' is larger than {MAX_FILE_BYTES // 1000} KB.")
        try:
            decoded[path] = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise SkillError(f"'{path}' is not UTF-8 text.") from None
    # SKILL.md must be at the skill root (accept any casing, normalise the name).
    roots = [p for p in decoded if p.lower() == "skill.md"]
    if len(roots) != 1:
        raise SkillError("The skill must contain exactly one SKILL.md at its top level.")
    if roots[0] != "SKILL.md":
        decoded["SKILL.md"] = decoded.pop(roots[0])
    return decoded


def _read_zip(data: bytes) -> Dict[str, bytes]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise SkillError("The .zip file is corrupt or not a zip archive.") from None
    with zf:
        entries = []
        for info in zf.infolist():
            name = info.filename
            if info.is_dir() or name.startswith("__MACOSX/") or PurePosixPath(name).name in IGNORED_NAMES:
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                raise SkillError(f"Symbolic links are not allowed in skills: '{name}'.")
            if info.flag_bits & 0x1:
                raise SkillError("Encrypted zip files are not supported.")
            entries.append(info)
        if not entries:
            raise SkillError("The .zip file is empty.")
        if len(entries) > MAX_FILES:
            raise SkillError(f"A skill can contain at most {MAX_FILES} files.")
        # Check declared sizes before decompressing anything (zip-bomb protection).
        if sum(i.file_size for i in entries) > MAX_TOTAL_BYTES or any(i.file_size > MAX_FILE_BYTES for i in entries):
            raise SkillError("Skill is too large (max 1 MB of text, 256 KB per file).")
        paths = [_check_path(i.filename) for i in entries]
        # Strip a single wrapping folder (e.g. my-skill/SKILL.md) when SKILL.md isn't already at the root.
        top = {p.split("/")[0] for p in paths}
        if len(top) == 1 and all("/" in p for p in paths):
            prefix = next(iter(top)) + "/"
            paths = [p[len(prefix):] for p in paths]
        files: Dict[str, bytes] = {}
        seen: set = set()
        for info, path in zip(entries, paths):
            with zf.open(info) as fh:
                content = fh.read(MAX_FILE_BYTES + 1)
            if len(content) > MAX_FILE_BYTES:
                raise SkillError(f"'{path}' is larger than {MAX_FILE_BYTES // 1000} KB.")
            if path.lower() in seen:
                raise SkillError(f"Duplicate file in skill: '{path}'.")
            seen.add(path.lower())
            files[path] = content
        return files


def parse_upload(filename: str, data: bytes) -> tuple[str, str, Dict[str, str]]:
    """Validate an uploaded .md or .zip skill. Returns (name, description, files)."""
    if not data:
        raise SkillError("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise SkillError("Upload is too large (max 1 MB).")
    suffix = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
    if suffix == ".zip":
        raw = _read_zip(data)
    elif suffix == ".md":
        raw = {"SKILL.md": data}
    else:
        raise SkillError("Upload a SKILL.md file or a .zip of a skill folder.")
    files = _validate_files(raw)
    name, description = _validate_skill_md(files["SKILL.md"])
    return name, description, files


# ---------------------------------------------------------------- store
class SkillStore:
    """Built-in library + uploaded skills. In-memory for the MVP; per-tenant table in the SaaS version."""

    def __init__(self, library_dir: Path = LIBRARY_DIR) -> None:
        self._lock = threading.Lock()
        self._skills: Dict[str, Skill] = {}
        for folder in sorted(p for p in library_dir.iterdir() if p.is_dir()):
            raw = {str(f.relative_to(folder).as_posix()): f.read_bytes() for f in folder.rglob("*") if f.is_file()}
            files = _validate_files(raw)
            name, description = _validate_skill_md(files["SKILL.md"])
            self._skills[f"builtin:{name}"] = Skill(f"builtin:{name}", name, description, "builtin", files)

    def list(self) -> List[Skill]:
        return sorted(self._skills.values(), key=lambda s: (s.source != "builtin", s.name))

    def get(self, skill_id: str) -> Optional[Skill]:
        return self._skills.get(skill_id)

    def add_upload(self, filename: str, data: bytes) -> tuple[Skill, bool]:
        name, description, files = parse_upload(filename, data)
        skill_id = f"uploaded:{name}"
        with self._lock:
            replaced = skill_id in self._skills
            self._skills[skill_id] = Skill(skill_id, name, description, "uploaded", files)
            return self._skills[skill_id], replaced

    def delete(self, skill_id: str) -> None:
        skill = self._skills.get(skill_id)
        if not skill:
            raise KeyError(skill_id)
        if skill.source == "builtin":
            raise SkillError("Built-in skills cannot be deleted.")
        with self._lock:
            self._skills.pop(skill_id, None)

    def resolve(self, skill_ids: List[str]) -> List[Skill]:
        """Resolve the skills selected for an agent, enforcing existence, limits and unique names."""
        if len(skill_ids) > MAX_SKILLS_PER_AGENT:
            raise SkillError(f"An agent can use at most {MAX_SKILLS_PER_AGENT} skills.")
        skills, names = [], set()
        for skill_id in dict.fromkeys(skill_ids):
            skill = self._skills.get(skill_id)
            if not skill:
                raise SkillError(f"Unknown skill '{skill_id}'. It may have been deleted — reselect your skills.")
            if skill.name in names:
                raise SkillError(f"Two selected skills are both named '{skill.name}'. Select only one of them.")
            names.add(skill.name)
            skills.append(skill)
        return skills


skill_store = SkillStore()
