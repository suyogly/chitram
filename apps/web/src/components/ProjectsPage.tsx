import { mediaUrl } from "../api/tenant";
import { useNavigate } from "@tanstack/react-router";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { ProjectCard } from "../api/types";
import { fmtDur } from "../lib/format";
import { Button, Choice, Input } from "./ui";

export function ProjectsPage() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState<ProjectCard[]>([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [toast, setToast] = useState("");
  const [drag, setDrag] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  async function reload() {
    const data = await api.projects();
    if (!data.projects.length) {
      await api.seedDemo();
      const seeded = await api.projects();
      setProjects(seeded.projects);
      return;
    }
    setProjects(data.projects);
  }

  useEffect(() => {
    reload().catch((err: Error) => setToast(err.message));
  }, []);

  const visible = useMemo(() => {
    return projects.filter((p) => {
      if (search && !`${p.name} ${p.script_label}`.toLowerCase().includes(search.toLowerCase())) return false;
      if (filter === "9:16") return p.aspect === "9:16";
      if (filter === "16:9") return p.aspect === "16:9";
      return true;
    });
  }, [projects, search, filter]);

  async function upload(file: File) {
    setToast(`Uploading ${file.name}`);
    const card = await api.upload(file);
    await reload();
    setToast(`Processing ${card.name}`);
  }

  const ready = projects.filter((p) => p.ready).length;

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <h1>Chitram</h1>
          <span className="slash">/</span>
          <span className="crumb">Projects</span>
        </div>
        <div className="top-right">
          <label className="search">
            <span className="ms sm">search</span>
            <Input placeholder="Search videos" aria-label="Search videos" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <Button className="primary" onClick={() => fileRef.current?.click()}>
            <span className="ms sm" style={{ color: "#faf7f2" }}>add</span> New video
          </Button>
        </div>
      </header>
      {toast ? <div className="status-banner" role="status">{toast}</div> : null}
      <div className="projects-head">
        <div>
          <h2>Recent videos</h2>
          <p>{projects.length} project{projects.length === 1 ? "" : "s"} · {ready} ready · Romanized and Devanagari</p>
        </div>
        <Choice
          className="filters"
          ariaLabel="Filter projects"
          value={filter}
          onChange={setFilter}
          options={[{ value: "all", label: "All" }, { value: "9:16", label: "9:16 Reels" }, { value: "16:9", label: "16:9" }]}
        />
      </div>
      <section className="grid">
        {visible.map((p, i) => (
          <article key={p.id} className={`card ${i === 0 ? "selected" : ""}`} onClick={() => navigate({ to: "/projects/$jobId", params: { jobId: p.id }, search: { tab: "style", export: false } })}>
            <div className="thumb-wrap">
              <img src={mediaUrl(`/api/projects/${encodeURIComponent(p.id)}/media/thumb`)} alt="" />
              <div className="dur">{fmtDur(p.duration)}</div>
              <div className="thumb-caption">
                {(p.preview_caption || "").split(" ").filter(Boolean).map((w) => (
                  <span key={w} className={w === p.spoken_word ? "spoken" : ""}>{w}</span>
                ))}
              </div>
            </div>
            <div className="card-meta">
              <div className="row">
                <h3>{p.name}</h3>
                <span className={`badge ${i === 0 ? "gold" : ""}`}>{p.aspect}</span>
              </div>
              <div className="sub">{p.script_label} · {p.edited}{p.status?.error ? " · Error" : ""}</div>
            </div>
          </article>
        ))}
        <Button
          className={`drop ${drag ? "drag" : ""}`}
          onClick={() => fileRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]).catch((err: Error) => setToast(err.message));
          }}
        >
          <div className="up"><span className="ms">upload</span></div>
          <strong>Drop a video</strong>
          <span>MP4 or MOV · Auto-caption</span>
        </Button>
      </section>
      <input ref={fileRef} type="file" accept="video/mp4,video/quicktime,.mp4,.mov" hidden onChange={(e) => {
        const file = e.target.files?.[0];
        if (file) upload(file).catch((err: Error) => setToast(err.message));
        e.target.value = "";
      }} />
    </>
  );
}
