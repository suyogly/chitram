import type {
  EditorPayload,
  EditorState,
  ExportResult,
  JobStatus,
  PacingState,
  ProjectCard,
} from "./types";
import { tenantHeaders } from "./tenant";

const API = "";

async function parse<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const message = data?.error?.message || data?.detail || res.statusText;
    throw new Error(typeof message === "string" ? message : "Request failed");
  }
  return data as T;
}

export const api = {
  projects: () => fetch(`${API}/api/projects`, { headers: tenantHeaders() }).then((r) => parse<{ projects: ProjectCard[]; count: number }>(r)),
  seedDemo: () => fetch(`${API}/api/seed-demo`, { method: "POST", headers: tenantHeaders() }).then((r) => parse<{ projects: ProjectCard[] }>(r)),
  upload: (file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return fetch(`${API}/api/projects`, { method: "POST", body, headers: tenantHeaders() }).then((r) => parse<ProjectCard>(r));
  },
  status: (job: string) => fetch(`${API}/api/projects/${encodeURIComponent(job)}/status`, { headers: tenantHeaders() }).then((r) => parse<JobStatus>(r)),
  editor: (job: string) => fetch(`${API}/api/projects/${encodeURIComponent(job)}/editor`, { headers: tenantHeaders() }).then((r) => parse<EditorPayload>(r)),
  patch: (job: string, patch: Partial<EditorState>) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/editor`, {
      method: "PUT",
      headers: tenantHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(patch),
    }).then((r) => parse<EditorState>(r)),
  undo: (job: string) => fetch(`${API}/api/projects/${encodeURIComponent(job)}/undo`, { method: "POST", headers: tenantHeaders() }).then((r) => parse<EditorState>(r)),
  redo: (job: string) => fetch(`${API}/api/projects/${encodeURIComponent(job)}/redo`, { method: "POST", headers: tenantHeaders() }).then((r) => parse<EditorState>(r)),
  split: (job: string, t: number) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/split`, {
      method: "POST",
      headers: tenantHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ t }),
    }).then((r) => parse<EditorState>(r)),
  remove: (job: string) => fetch(`${API}/api/projects/${encodeURIComponent(job)}/delete`, { method: "POST", headers: tenantHeaders() }).then((r) => parse<EditorState>(r)),
  addCaption: (job: string, body: { text: string; start: number; end: number }) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/captions`, {
      method: "POST",
      headers: tenantHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
    }).then((r) => parse<EditorState>(r)),
  pacing: (job: string, body: Partial<PacingState>) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/pacing`, {
      method: "POST",
      headers: tenantHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
    }).then((r) => parse<EditorState>(r)),
  restoreCut: (job: string, cutId: number) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/cuts/${cutId}/restore`, { method: "POST", headers: tenantHeaders() }).then((r) => parse<EditorState>(r)),
  keepCut: (job: string, cutId: number) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/cuts/${cutId}/keep`, { method: "POST", headers: tenantHeaders() }).then((r) => parse<EditorState>(r)),
  process: (job: string) => fetch(`${API}/api/projects/${encodeURIComponent(job)}/process`, { method: "POST", headers: tenantHeaders() }).then((r) => parse<{ started: boolean; job: string }>(r)),
  uploadExternalAudio: (job: string, file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return fetch(`${API}/api/projects/${encodeURIComponent(job)}/external-audio`, { method: "POST", body, headers: tenantHeaders() }).then((r) => parse<EditorState>(r));
  },
  removeExternalAudio: (job: string) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/external-audio`, { method: "DELETE", headers: tenantHeaders() }).then((r) => parse<EditorState>(r)),
  exportJob: (job: string, captions: "burned" | "srt", script: string) =>
    fetch(`${API}/api/projects/${encodeURIComponent(job)}/export`, {
      method: "POST",
      headers: tenantHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ captions, script }),
    }).then((r) => parse<ExportResult>(r)),
};
