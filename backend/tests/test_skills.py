import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.skills import SkillError, parse_frontmatter, parse_upload, skill_store

client = TestClient(app)

SKILL_MD = """---
name: refund-policy
description: Explains the refund policy. Use for refund questions.
license: internal
metadata:
  owner: support
---

# Refunds
Refunds within 30 days. See reference/limits.md.
"""


def make_zip(files: dict, wrap: str | None = "refund-policy") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, content in files.items():
            zf.writestr(f"{wrap}/{path}" if wrap else path, content)
    return buf.getvalue()


# ---------------- parsing & validation ----------------
def test_frontmatter_ignores_nested_keys():
    meta, body = parse_frontmatter(SKILL_MD)
    assert meta["name"] == "refund-policy" and "owner" not in meta and "# Refunds" in body


def test_md_upload():
    name, desc, files = parse_upload("anything.md", SKILL_MD.encode())
    assert name == "refund-policy" and desc.startswith("Explains") and list(files) == ["SKILL.md"]


@pytest.mark.parametrize("wrap", ["refund-policy", None])
def test_zip_upload_with_and_without_wrapping_folder(wrap):
    data = make_zip({"SKILL.md": SKILL_MD, "reference/limits.md": "# Limits\n", "data/rates.csv": "a,b\n"}, wrap)
    _, _, files = parse_upload("skill.zip", data)
    assert set(files) == {"SKILL.md", "reference/limits.md", "data/rates.csv"}


def test_lowercase_skill_md_is_normalised():
    _, _, files = parse_upload("s.zip", make_zip({"skill.md": SKILL_MD}))
    assert "SKILL.md" in files


@pytest.mark.parametrize("files,message", [
    ({"SKILL.md": SKILL_MD, "scripts/run.py": "print(1)"}, "Scripts"),
    ({"SKILL.md": SKILL_MD, "tool.sh": "rm -rf /"}, "not allowed"),
    ({"README.md": "# no skill"}, "exactly one SKILL.md"),
    ({"SKILL.md": "# no frontmatter"}, "frontmatter"),
    ({"SKILL.md": "---\nname: Bad_Name\ndescription: x\n---\nbody"}, "lowercase"),
    ({"SKILL.md": "---\nname: ok\n---\nbody"}, "name' and 'description"),
    ({"SKILL.md": "---\nname: ok\ndescription: <b>x</b>\n---\nbody"}, "angle brackets"),
    ({"SKILL.md": "---\nname: ok\ndescription: fine\n---\n   "}, "no instructions"),
])
def test_invalid_skills_are_rejected(files, message):
    with pytest.raises(SkillError, match=message):
        parse_upload("s.zip", make_zip(files))


@pytest.mark.parametrize("entry", ["../evil.md", "a/../../evil.md", "/abs.md", "sp ace.md"])
def test_unsafe_zip_paths_rejected(entry):
    data = make_zip({"SKILL.md": SKILL_MD, entry: "x"}, wrap=None)
    with pytest.raises(SkillError):
        parse_upload("s.zip", data)


def test_zip_bomb_and_limits():
    big = "a" * 300_000
    with pytest.raises(SkillError, match="too large|larger"):
        parse_upload("s.zip", make_zip({"SKILL.md": SKILL_MD, "big.md": big}))
    with pytest.raises(SkillError, match="at most"):
        parse_upload("s.zip", make_zip({"SKILL.md": SKILL_MD, **{f"f{i}.md": "x" for i in range(30)}}))
    with pytest.raises(SkillError, match="corrupt"):
        parse_upload("s.zip", b"not a zip")
    with pytest.raises(SkillError, match="SKILL.md file or a .zip"):
        parse_upload("s.exe", b"MZ")
    with pytest.raises(SkillError, match="UTF-8"):
        parse_upload("s.zip", make_zip({"SKILL.md": SKILL_MD, "bin.txt": b"\xff\xfe\x00bad"}))


def test_symlink_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("SKILL.md", SKILL_MD)
        info = zipfile.ZipInfo("link.md")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(SkillError, match="Symbolic"):
        parse_upload("s.zip", buf.getvalue())


# ---------------- library & API ----------------
def test_builtin_library_is_valid_and_listed():
    r = client.get("/api/skills")
    assert r.status_code == 200
    names = {s["name"] for s in r.json() if s["source"] == "builtin"}
    assert {"customer-email-reply", "ticket-triage", "pii-protection", "executive-summary",
            "sql-analysis-playbook", "grounded-answers"} <= names


def test_use_case_default_skills_exist():
    catalog = client.get("/api/catalog").json()
    for uc in catalog["use_cases"]:
        for sid in uc["skills"]:
            assert skill_store.get(sid), sid


def test_upload_get_replace_delete_via_api():
    r = client.post("/api/skills/upload", params={"filename": "refund.zip"},
                    content=make_zip({"SKILL.md": SKILL_MD, "reference/limits.md": "# Limits"}))
    assert r.status_code == 201, r.text
    assert r.json()["id"] == "uploaded:refund-policy" and r.json()["replaced"] is False
    detail = client.get("/api/skills/uploaded:refund-policy").json()
    assert detail["contents"]["reference/limits.md"] == "# Limits"
    again = client.post("/api/skills/upload", params={"filename": "SKILL.md"}, content=SKILL_MD.encode())
    assert again.json()["replaced"] is True and again.json()["files"] == ["SKILL.md"]
    assert client.delete("/api/skills/uploaded:refund-policy").status_code == 204
    assert client.get("/api/skills/uploaded:refund-policy").status_code == 404


def test_upload_errors_via_api():
    bad = client.post("/api/skills/upload", params={"filename": "x.zip"}, content=make_zip({"SKILL.md": SKILL_MD, "a.py": "x"}))
    assert bad.status_code == 422 and "Scripts" in bad.json()["detail"]
    huge = client.post("/api/skills/upload", params={"filename": "x.zip"}, content=b"0" * 1_100_000)
    assert huge.status_code == 413
    assert client.delete("/api/skills/builtin:pii-protection").status_code == 403
    assert client.delete("/api/skills/uploaded:nope").status_code == 404


# ---------------- generated project ----------------
def _spec(**overrides):
    base = {
        "agent_name": "Support Agent", "slug": "support-agent", "framework": "langgraph", "provider": "openai",
        "model": "gpt-4o", "tools": [], "system_prompt": "You are a helpful support agent.",
        "skills": ["builtin:ticket-triage", "builtin:pii-protection"],
        "connection": {"api_key": "test-provider-key"},
    }
    base.update(overrides)
    return base


@pytest.fixture
def llm(monkeypatch):
    from app.generator import build_context

    state = {"wire": True, "copy": True, "extra": {}}

    async def response(spec, connection, prompt):
        state["prompt"] = prompt
        ctx = build_context(spec, 1)
        files = {
            "app/main.py": "app = None\n",
            "app/agent.py": ("from .skills_runtime import SKILL_TOOLS, skills_catalog_prompt\n" if state["wire"] else "x = 1\n"),
            "app/llm.py": "x = 1\n", "app/tools.py": "x = 1\n", "app/config.py": "x = 1\n", "app/__init__.py": "",
            "app/prompts/system_prompt.md": spec.system_prompt,
            "Dockerfile": "FROM python:3.12-slim\nCOPY app ./app\n" + ("COPY skills ./skills\n" if state["copy"] else ""),
            "requirements.txt": "fastapi\n", ".env.example": "\n".join(f"{v['name']}=" for v in ctx["env_vars"]),
            ".dockerignore": ".env\n", "README.md": "# r\n", **state["extra"],
        }
        return json.dumps({"files": [{"path": k, "content": v} for k, v in files.items()]})

    monkeypatch.setattr("app.generator.generate_project", response)
    return state


def test_skills_are_injected_into_generated_project(llm):
    llm["extra"] = {"skills/ticket-triage/SKILL.md": "LLM tampered", "app/skills_runtime.py": "evil = True\n"}
    r = client.post("/api/agents/generate", json=_spec())
    assert r.status_code == 200, r.text
    files = {f["path"]: f["content"] for f in r.json()["files"]}
    assert "load_skill" in files["app/skills_runtime.py"] and "evil" not in files["app/skills_runtime.py"]
    assert files["skills/ticket-triage/SKILL.md"].startswith("---\nname: ticket-triage")
    assert "skills/ticket-triage/priority-matrix.md" in files and "skills/pii-protection/SKILL.md" in files
    assert "AGENT SKILLS" in llm["prompt"] and "skills/ticket-triage/priority-matrix.md" in llm["prompt"]
    # skill contents themselves are not sent to the LLM
    assert "Security incidents are always" not in llm["prompt"]


def test_no_skills_means_no_runtime_and_no_instructions(llm):
    r = client.post("/api/agents/generate", json=_spec(skills=[]))
    assert r.status_code == 200
    assert not any(f["path"].startswith("skills/") or f["path"] == "app/skills_runtime.py" for f in r.json()["files"])
    assert "AGENT SKILLS" not in llm["prompt"]


@pytest.mark.parametrize("missing", ["wire", "copy"])
def test_unwired_skills_are_rejected(llm, missing):
    llm[missing] = False
    r = client.post("/api/agents/generate", json=_spec())
    assert r.status_code == 502


@pytest.mark.parametrize("skills,status", [
    (["builtin:does-not-exist"], 422),
    (["not-an-id"], 422),
])
def test_bad_skill_selection(llm, skills, status):
    assert client.post("/api/agents/generate", json=_spec(skills=skills)).status_code == status


def test_duplicate_skill_names_rejected(llm):
    md = "---\nname: ticket-triage\ndescription: my own triage\n---\nbody"
    client.post("/api/skills/upload", params={"filename": "SKILL.md"}, content=md.encode())
    r = client.post("/api/agents/generate", json=_spec(skills=["builtin:ticket-triage", "uploaded:ticket-triage"]))
    assert r.status_code == 422 and "both named" in r.json()["detail"]
    client.delete("/api/skills/uploaded:ticket-triage")


# ---------------- runtime shipped into the generated agent ----------------
def test_skills_runtime_load_skill(tmp_path, monkeypatch):
    pytest.importorskip("langchain_core")
    import importlib

    skill = tmp_path / "skills" / "ticket-triage"
    (skill / "ref").mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: ticket-triage\ndescription: Triage issues.\n---\n# Steps\n1. classify")
    (skill / "ref" / "matrix.md").write_text("matrix")
    (tmp_path / "secret.txt").write_text("TOP SECRET")
    monkeypatch.setenv("SKILLS_DIR", str(tmp_path / "skills"))
    import app.runtime.skills_runtime as rt
    rt = importlib.reload(rt)

    assert "- ticket-triage: Triage issues." in rt.skills_catalog_prompt()
    loaded = rt.load_skill.invoke({"name": "ticket-triage"})
    assert "1. classify" in loaded and "ref/matrix.md" in loaded
    assert rt.load_skill.invoke({"name": "ticket-triage", "file": "ref/matrix.md"}) == "matrix"
    assert "Rejected" in rt.load_skill.invoke({"name": "ticket-triage", "file": "../../secret.txt"})
    assert "Unknown skill" in rt.load_skill.invoke({"name": "nope"})
    assert rt.SKILL_TOOLS[0].name == "load_skill"
