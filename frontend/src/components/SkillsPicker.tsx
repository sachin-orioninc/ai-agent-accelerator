import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { SkillDetail, SkillSummary } from "../types";
import { Icon } from "./Icon";

interface Props {
  selected: string[];
  onChange: (ids: string[]) => void;
  notify: (m: string) => void;
  disabled?: boolean;
}

/** Pick pre-built skills or upload your own (SKILL.md or a .zip skill folder). */
export default function SkillsPicker({ selected, onChange, notify, disabled }: Props) {
  const [skills, setSkills] = useState<SkillSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [preview, setPreview] = useState<SkillDetail | null>(null);
  const [previewFile, setPreviewFile] = useState("SKILL.md");
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api.skills().then(setSkills).catch((e: Error) => setLoadError(e.message));
  }, []);
  useEffect(load, [load]);

  // Drop selections that no longer exist (e.g. an uploaded skill deleted in another tab).
  useEffect(() => {
    if (skills && selected.some((id) => !skills.some((s) => s.id === id))) {
      onChange(selected.filter((id) => skills.some((s) => s.id === id)));
    }
  }, [skills, selected, onChange]);

  const toggle = (id: string) => onChange(selected.includes(id) ? selected.filter((s) => s !== id) : [...selected, id]);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setUploadError(null);
    if (!/\.(md|zip)$/i.test(file.name)) {
      setUploadError("Upload a SKILL.md file or a .zip of a skill folder.");
      return;
    }
    setUploading(true);
    try {
      const skill = await api.uploadSkill(file);
      const list = await api.skills();
      setSkills(list);
      // Auto-select the new skill; unselect a built-in with the same name to avoid a name clash.
      const clash = list.find((s) => s.name === skill.name && s.id !== skill.id)?.id;
      onChange([...selected.filter((id) => id !== clash && id !== skill.id), skill.id]);
      notify(`Skill “${skill.name}” ${skill.replaced ? "updated" : "uploaded"} and selected.`);
    } catch (e) {
      setUploadError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  const openPreview = async (id: string) => {
    if (preview?.id === id) {
      setPreview(null);
      return;
    }
    try {
      setPreview(await api.skill(id));
      setPreviewFile("SKILL.md");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Could not load skill.");
    }
  };

  const remove = async (id: string) => {
    if (confirmDelete !== id) {
      setConfirmDelete(id);
      return;
    }
    setConfirmDelete(null);
    try {
      await api.deleteSkill(id);
      onChange(selected.filter((s) => s !== id));
      if (preview?.id === id) setPreview(null);
      load();
      notify("Skill deleted.");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Delete failed.");
    }
  };

  const nameCounts = (skills ?? []).reduce<Record<string, number>>((acc, s) => {
    if (selected.includes(s.id)) acc[s.name] = (acc[s.name] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div className="field">
      <div className="field-label">
        <label>Agent Skills</label>
        <span className="aside">{selected.length} selected · loaded on demand</span>
      </div>

      {loadError && <div className="alert error"><Icon name="alert" size={14} /> <pre>{loadError}</pre></div>}
      {!skills && !loadError && <div className="muted small">Loading skills…</div>}

      {skills && (
        <div className="skills-list">
          {skills.map((s) => {
            const on = selected.includes(s.id);
            return (
              <div key={s.id} className={`skill ${on ? "on" : ""}`}>
                <label className="skill-main">
                  <input type="checkbox" checked={on} onChange={() => toggle(s.id)} />
                  <span>
                    <span className="skill-name">
                      {s.name}
                      <span className={`badge ${s.source === "builtin" ? "builtin" : "uploaded"}`}>
                        {s.source === "builtin" ? "Built-in" : "Uploaded"}
                      </span>
                      {s.files.length > 1 && <span className="muted small">· {s.files.length} files</span>}
                    </span>
                    <span className="tool-desc">{s.description}</span>
                    {on && nameCounts[s.name] > 1 && <span className="field-error">Another selected skill has the same name.</span>}
                  </span>
                </label>
                <div className="skill-actions">
                  <button type="button" className="btn outline xs" onClick={() => openPreview(s.id)} aria-expanded={preview?.id === s.id}>
                    <Icon name="eye" size={12} /> {preview?.id === s.id ? "Hide" : "View"}
                  </button>
                  {s.source === "uploaded" && (
                    <button type="button" className={`btn xs ${confirmDelete === s.id ? "danger" : "outline"}`} onClick={() => remove(s.id)}
                      onBlur={() => setConfirmDelete((c) => (c === s.id ? null : c))}>
                      {confirmDelete === s.id ? "Confirm delete" : "Delete"}
                    </button>
                  )}
                </div>
                {preview?.id === s.id && (
                  <div className="skill-preview">
                    {preview.files.length > 1 && (
                      <div className="lang-tabs">
                        {preview.files.map((f) => (
                          <button type="button" key={f} className={`tab ${previewFile === f ? "active" : ""}`} onClick={() => setPreviewFile(f)}>{f}</button>
                        ))}
                      </div>
                    )}
                    <pre className="snippet">{preview.contents[previewFile]}</pre>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div
        className={`dropzone ${dragOver ? "over" : ""} ${disabled ? "disabled" : ""}`}
        onDragOver={(e) => { e.preventDefault(); if (!disabled) setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => { e.preventDefault(); setDragOver(false); if (!disabled) upload(e.dataTransfer.files[0]); }}
      >
        <Icon name="download" size={16} className="flip" />
        <span>
          Drop a <code>SKILL.md</code> or a skill folder <code>.zip</code> here, or{" "}
          <button type="button" className="linklike" onClick={() => fileInput.current?.click()} disabled={uploading}>
            {uploading ? "uploading…" : "browse"}
          </button>
        </span>
        <input ref={fileInput} type="file" accept=".md,.zip" hidden onChange={(e) => upload(e.target.files?.[0])} />
      </div>
      {uploadError && <div className="field-error" role="alert">{uploadError}</div>}
      <div className="field-hint">
        Agent Skills format: SKILL.md with <code>name</code> and <code>description</code> frontmatter, plus optional reference files
        (.md, .txt, .json, .csv, .yaml). Scripts are not accepted. Only skill names and descriptions go into the prompt; the agent
        loads full instructions with a <code>load_skill</code> tool when relevant.
      </div>
    </div>
  );
}
