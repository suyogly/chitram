import { mediaUrl } from "../api/tenant";
import { useNavigate, useParams, useSearch } from "@tanstack/react-router";
import gsap from "gsap";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import { api } from "../api/client";
import type { EditorPayload, InspectorTab } from "../api/types";
import { CaptionPanel } from "./editor/CaptionPanel";
import { ExportDialog } from "./editor/ExportDialog";
import { Inspector } from "./editor/Inspector";
import { Timeline } from "./editor/Timeline";
import { mapCuts, toggle } from "./editor/helpers";
import { isHighlight } from "./editor/highlight";
import { fmtClock, fmtTime, fmtTotal, stripStops } from "../lib/format";
import { Button, Choice, StepProgress, Tip } from "./ui";

export function EditorPage() {
  const { jobId } = useParams({ from: "/projects/$jobId" });
  const search = useSearch({ from: "/projects/$jobId" });
  const navigate = useNavigate();
  const tab = (search.tab || "style") as InspectorTab;
  const [payload, setPayload] = useState<EditorPayload | null>(null);
  const [selectedCaption, setSelectedCaption] = useState<string | null>(null);
  const [selectedCut, setSelectedCut] = useState<number | null>(null);
  const [capSearch, setCapSearch] = useState("");
  const [capSearchOpen, setCapSearchOpen] = useState(false);
  const [exportMode, setExportMode] = useState<"burned" | "srt">("burned");
  const [toast, setToast] = useState("");
  const [retrying, setRetrying] = useState(false);
  const [time, setTime] = useState(25.5);
  const videoRef = useRef<HTMLVideoElement>(null);
  const waveRef = useRef<HTMLCanvasElement>(null);
  const captionRef = useRef<HTMLDivElement>(null);
  const pendingStyle = useRef<Record<string, unknown>>({});
  // Style edits are applied locally at once and saved in order. Each save sends
  // only the changed fields (the API merges them), so fast clicks on + / - or a
  // slider never overwrite each other with a stale copy of the style.
  const saveChain = useRef<Promise<unknown>>(Promise.resolve());
  const payloadRef = useRef<EditorPayload | null>(null);
  payloadRef.current = payload;
  function styleNow(): Record<string, unknown> {
    return { ...((payloadRef.current?.state.style as unknown as Record<string, unknown>) || {}), ...pendingStyle.current };
  }
  function patchStyle(patch: Record<string, unknown>) {
    pendingStyle.current = { ...pendingStyle.current, ...patch };
    setPayload((cur) => (cur ? { ...cur, state: { ...cur.state, style: { ...cur.state.style, ...patch } } } : cur));
    saveChain.current = saveChain.current
      .then(() => api.patch(jobId, { style: patch } as never))
      .then(() => reload())
      .then((next) => {
        // drop pending values the server has confirmed
        const srv = next.state.style as unknown as Record<string, unknown>;
        const left: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(pendingStyle.current)) if (srv[k] !== v) left[k] = v;
        pendingStyle.current = left;
      })
      .catch((err: Error) => setToast(err.message));
  }

  // Caption drag on the preview. The layer element is kept in a ref-like local:
  // React clears event.currentTarget after the handler returns, so pointer moves
  // must not read it from the event.
  const drag = useRef<{ id: number; frame: DOMRect; dx: number; dy: number; moved: boolean; x: number; y: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [snapX, setSnapX] = useState(false);
  function onCaptionPointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const layer = e.currentTarget;
    const frame = (layer.parentElement as HTMLElement).getBoundingClientRect();
    const box = layer.getBoundingClientRect();
    layer.setPointerCapture(e.pointerId);
    drag.current = {
      id: e.pointerId, frame,
      dx: e.clientX - (box.left + box.width / 2),
      dy: e.clientY - (box.top + box.height / 2),
      moved: false,
      x: Number(styleNow().caption_x ?? 0.5), y: Number(styleNow().caption_y ?? 0.75),
    };
    e.preventDefault();
  }
  function dragTo(e: ReactPointerEvent<HTMLDivElement>) {
    const d = drag.current;
    const layer = captionRef.current;
    if (!d || !layer || d.id !== e.pointerId) return null;
    let x = (e.clientX - d.dx - d.frame.left) / d.frame.width;
    let y = (e.clientY - d.dy - d.frame.top) / d.frame.height;
    const snap = Math.abs(x - 0.5) < 0.02;
    if (snap) x = 0.5;
    x = Math.min(0.98, Math.max(0.02, x));
    y = Math.min(0.98, Math.max(0.02, y));
    // Keep the caption inside the frame while dragging, with the same rule the
    // preview uses after release, so it stops at the edge instead of sliding
    // out and jumping back, and the saved position is the one shown.
    const fw = d.frame.width, fh = d.frame.height;
    const lw = layer.offsetWidth, lh = layer.offsetHeight;
    const mx = fw * 0.02, my = fh * 0.01;
    x = lw >= fw - 2 * mx ? 0.5 : Math.min(Math.max(x, (mx + lw / 2) / fw), (fw - mx - lw / 2) / fw);
    y = lh >= fh - 2 * my ? 0.5 : Math.min(Math.max(y, (my + lh / 2) / fh), (fh - my - lh / 2) / fh);
    d.moved = true; d.x = x; d.y = y;
    layer.style.left = x * 100 + "%";
    layer.style.top = y * 100 + "%";
    setSnapX(snap);
    return d;
  }
  function onCaptionPointerMove(e: ReactPointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    if (!dragging) setDragging(true);
    dragTo(e);
  }
  function onCaptionPointerUp(e: ReactPointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    dragTo(e);
    drag.current = null;
    setDragging(false);
    setSnapX(false);
    try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* released */ }
    if (d.moved) patchStyle({ caption_x: Math.round(d.x * 10000) / 10000, caption_y: Math.round(d.y * 10000) / 10000 });
  }

  // Corner handles resize the caption: dragging a corner away from the centre
  // makes the text larger, towards the centre smaller.
  const resize = useRef<{ id: number; cx: number; cy: number; d0: number; size0: number; size: number } | null>(null);
  function onHandleDown(e: ReactPointerEvent<HTMLSpanElement>) {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    const layer = captionRef.current;
    if (!layer) return;
    const box = layer.getBoundingClientRect();
    const cx = box.left + box.width / 2, cy = box.top + box.height / 2;
    const size0 = Number(styleNow().size_px ?? 25);
    e.currentTarget.setPointerCapture(e.pointerId);
    resize.current = { id: e.pointerId, cx, cy, d0: Math.max(8, Math.hypot(e.clientX - cx, e.clientY - cy)), size0, size: size0 };
  }
  function onHandleMove(e: ReactPointerEvent<HTMLSpanElement>) {
    const r = resize.current;
    if (!r || r.id !== e.pointerId) return;
    e.stopPropagation();
    const d = Math.hypot(e.clientX - r.cx, e.clientY - r.cy);
    r.size = Math.min(64, Math.max(12, Math.round(r.size0 * (d / r.d0))));
    setPayload((cur) => (cur ? { ...cur, state: { ...cur.state, style: { ...cur.state.style, size_px: r.size } } } : cur));
  }
  function onHandleUp(e: ReactPointerEvent<HTMLSpanElement>) {
    const r = resize.current;
    if (!r || r.id !== e.pointerId) return;
    e.stopPropagation();
    resize.current = null;
    try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* released */ }
    if (r.size !== r.size0) patchStyle({ size_px: r.size });
    else setPayload((cur) => cur);
  }


  async function reload() {
    const next = await api.editor(jobId);
    const pending = pendingStyle.current;
    setPayload(Object.keys(pending).length ? { ...next, state: { ...next.state, style: { ...next.state.style, ...pending } } } : next);
    return next;
  }

  useEffect(() => {
    reload().then((next) => {
      const caps = next.state.captions[next.state.script] || [];
      const hit = caps.find((c) => c.start <= 25.5 && 25.5 <= c.end) || caps[0];
      setSelectedCaption(hit?.id || null);
      const cut = next.cuts.cuts.find((c) => c.kind === "retake") || next.cuts.cuts[0];
      setSelectedCut(cut?.id ?? null);
      requestAnimationFrame(() => {
        if (videoRef.current) videoRef.current.currentTime = Math.min(25.5, (next.probe.duration || 55) - 0.1);
      });
    }).catch((err: Error) => setToast(err.message));
  }, [jobId]);

  useEffect(() => {
    // "Processing again…" is cleared when the retry ends, whether it succeeds
    // or fails again (a failed retry shows the real error in the failure banner).
    if (payload?.status?.ready || payload?.status?.stage === "error") {
      setToast((current) => (current === "Processing again…" ? "" : current));
    }
  }, [payload?.status?.ready, payload?.status?.stage]);

  useEffect(() => {
    const st = payload?.status;
    if (!st || st.ready || st.stage === "error") return;
    const id = window.setInterval(() => { reload().catch(() => undefined); }, 2500);
    return () => window.clearInterval(id);
  }, [payload?.status?.stage, payload?.status?.ready, jobId]);

  useEffect(() => {
    // A 16:9 project never scans for the face, so its face stays pending and
    // must not be polled. Only a ready 9:16 / 4:5 project waits for the locked
    // centre: the server computes it in the background and reports
    // face.pending until it is done, so keep reloading until it arrives (the
    // preview would otherwise stay centred).
    if (!payload?.status?.ready || !payload?.face?.pending) return;
    const faceAspect = payload?.state?.format?.aspect || "9:16";
    if (faceAspect !== "9:16" && faceAspect !== "4:5") return;
    const id = window.setInterval(() => { reload().catch(() => undefined); }, 2500);
    return () => window.clearInterval(id);
  }, [payload?.status?.ready, payload?.face?.pending, payload?.state?.format?.aspect, jobId]);

  const captions = useMemo(() => {
    if (!payload) return [];
    return payload.state.captions[payload.state.script] || [];
  }, [payload]);

  const style = useMemo(() => {
    if (!payload) return null;
    const base = payload.state.style;
    const over = selectedCaption ? payload.state.caption_overrides?.[selectedCaption] : undefined;
    return base.scope === "this" && over ? { ...base, ...over } : base;
  }, [payload, selectedCaption]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    let raf = 0;
    const tick = () => {
      setTime(video.currentTime || 0);
      if (!video.paused && !video.ended) raf = requestAnimationFrame(tick);
    };
    const onPlay = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(tick); };
    const onStop = () => {
      cancelAnimationFrame(raf);
      setTime(video.currentTime || 0);
      // a seek while playing fires "seeked" without another "play"; keep following the video
      if (!video.paused && !video.ended) raf = requestAnimationFrame(tick);
    };
    const onTime = () => { if (video.paused) setTime(video.currentTime || 0); };
    video.addEventListener("play", onPlay);
    video.addEventListener("pause", onStop);
    video.addEventListener("ended", onStop);
    video.addEventListener("seeked", onStop);
    video.addEventListener("timeupdate", onTime);
    return () => {
      cancelAnimationFrame(raf);
      video.removeEventListener("play", onPlay);
      video.removeEventListener("pause", onStop);
      video.removeEventListener("ended", onStop);
      video.removeEventListener("seeked", onStop);
      video.removeEventListener("timeupdate", onTime);
    };
  }, [payload]);

  useEffect(() => {
    const layer = captionRef.current;
    if (!layer || !style) return;
    const words = layer.querySelectorAll<HTMLElement>(".caption-word");
    words.forEach((el) => {
      const spoken = el.dataset.spoken === "1";
      gsap.to(el, {
        color: spoken ? style.spoken_color : style.supporting_color,
        duration: 0.1,
        ease: "none",
      });
    });
  }, [time, style, captions]);

  // Preview captions keep the editor's usual look: size_px is drawn as CSS
  // pixels, as before. A line is shrunk only when it would run past the frame
  // edges and the user did not pick a caption width (a fixed width wraps).
  const aspectNow = payload?.state.format.aspect || "9:16";
  useLayoutEffect(() => {
    const layer = captionRef.current;
    const frame = layer?.parentElement;
    if (!layer || !frame || !style) return;
    const fit = () => {
      const line = layer.querySelector<HTMLElement>(".caption-line");
      const fw = frame.clientWidth;
      if (!fw) return;
      layer.style.setProperty("--cap-size", (style.size_px || 25) + "px");
      const widthPct = Number((style as { caption_width?: number }).caption_width || 0);
      layer.style.width = widthPct > 0 ? widthPct + "%" : "";
      layer.classList.toggle("fixed-width", widthPct > 0);
      if (line) {
        line.style.transform = "";
        const avail = fw * 0.96;
        const lw = line.scrollWidth;
        line.style.transform = lw > avail && widthPct <= 0 ? "scale(" + (avail / lw).toFixed(4) + ")" : "";
      }
      // Moved or resized captions stay inside the frame, like the export.
      const px = Number(style!.caption_x ?? 0.5), py = Number(style!.caption_y ?? 0.75);
      const edited = widthPct > 0 || Math.abs(px - 0.5) > 1e-4 || Math.abs(py - 0.75) > 1e-4;
      if (edited) {
        const fh = frame.clientHeight;
        const lw2 = layer.offsetWidth, lh2 = layer.offsetHeight;
        const mx = fw * 0.02, my = fh * 0.01;
        const cx = lw2 >= fw - 2 * mx ? 0.5 : Math.min(Math.max(px, (mx + lw2 / 2) / fw), (fw - mx - lw2 / 2) / fw);
        const cy = lh2 >= fh - 2 * my ? 0.5 : Math.min(Math.max(py, (my + lh2 / 2) / fh), (fh - my - lh2 / 2) / fh);
        layer.style.left = (cx * 100).toFixed(3) + "%";
        layer.style.top = (cy * 100).toFixed(3) + "%";
      } else {
        layer.style.left = (px * 100) + "%";
        layer.style.top = (py * 100) + "%";
      }
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(frame);
    return () => ro.disconnect();
  }, [style, captions, time, aspectNow, tab, selectedCaption]);

  if (!payload || !style) return <div className="status-banner" role="status">{toast || "Loading editor…"}</div>;

  const aspect = payload.state.format.aspect || "9:16";
  const frameClass = aspect === "4:5" ? "r45" : aspect === "16:9" ? "r169" : "";
  const active = captions.find((c) => c.visible !== false && c.start <= time && time <= c.end);
  const mappedCuts = mapCuts(payload);

  async function save(patch: Record<string, unknown>) {
    await api.patch(jobId, patch as never);
    await reload();
  }

  function setTab(next: InspectorTab) {
    navigate({ to: "/projects/$jobId", params: { jobId }, search: { tab: next, export: false } });
  }

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <h1>Chitram</h1><span className="slash">/</span><span className="crumb">{payload.project.name}</span>
        </div>
        <div className="script-switch">
          <Choice
            className="script-switch-group"
            ariaLabel="Caption script"
            value={payload.state.script === "devanagari" ? "devanagari" : "romanized"}
            onChange={(v) => save({ script: v })}
            options={[{ value: "romanized", label: "Romanized" }, { value: "devanagari", label: "Devanagari + English" }]}
          />
        </div>
        <div className="top-right">
          <Tip label="Change aspect ratio">
            <Button className="pill" onClick={() => setTab("format")}><span className="ms sm">crop_portrait</span> {aspect}</Button>
          </Tip>
          <Button className="primary" onClick={() => navigate({ to: "/projects/$jobId", params: { jobId }, search: { tab, export: true } })}>Export</Button>
        </div>
      </header>
      {toast ? <div className="status-banner" role="status">{toast}</div> : null}
      {payload.status?.stage === "error" ? (
        <div className="failure-banner" role="alert">
          <div>
            <strong>Processing failed.</strong>{" "}
            <span>{payload.status.error || "The video could not be processed."}</span>
          </div>
          <Button className="primary" disabled={retrying} onClick={async () => {
            setRetrying(true);
            try {
              await api.process(jobId);
              setToast("Processing again…");
              const next = await reload();
              // A retry that fails straight away can leave the status at "error"
              // the whole time, so the effect above never re-runs. Clear the
              // "Processing again…" message here so the real error shows.
              if (next?.status?.ready || next?.status?.stage === "error") {
                setToast((current) => (current === "Processing again…" ? "" : current));
              }
            } catch (err) {
              setToast((err as Error).message);
            } finally {
              setRetrying(false);
            }
          }}>{retrying ? "Retrying…" : "Retry processing"}</Button>
        </div>
      ) : payload.status && !payload.status.ready ? (
        <StepProgress label={`Processing this video… (${payload.status.stage})`} />
      ) : null}
      <div className="editor">
        <CaptionPanel
          tab={tab}
          captions={captions}
          cuts={mappedCuts}
          selectedCaption={selectedCaption}
          selectedCut={selectedCut}
          search={capSearch}
          searchOpen={capSearchOpen}
          onSearchOpen={() => setCapSearchOpen((v) => !v)}
          onSearch={setCapSearch}
          onSelect={(id) => {
            setSelectedCaption(id);
            const cap = captions.find((c) => c.id === id);
            if (cap && videoRef.current) videoRef.current.currentTime = cap.start + 0.05;
          }}
          onPlay={(cap) => { if (videoRef.current) { videoRef.current.currentTime = cap.start; videoRef.current.play(); } }}
          onEdit={async (id, text) => {
            const next = captions.map((c) => c.id === id ? { ...c, text: stripStops(text), words: stripStops(text).split(/\s+/).filter(Boolean) } : c);
            await save({ captions: { ...payload.state.captions, [payload.state.script]: next } });
          }}
          onToggle={async (id) => {
            const next = captions.map((c) => c.id === id ? { ...c, visible: c.visible === false } : c);
            await save({ captions: { ...payload.state.captions, [payload.state.script]: next } });
          }}
          onAdd={async () => {
            await api.addCaption(jobId, { text: "new caption", start: time, end: time + 1.2 });
            await reload();
          }}
          onCut={(id) => { setSelectedCut(id); setTab("cuts"); }}
        />
        <section className="stage">
          <div className={`frame ${frameClass}`}>
            <video
              ref={videoRef}
              src={mediaUrl(`/api/projects/${encodeURIComponent(jobId)}/media/preview`)}
              playsInline
              onLoadedMetadata={(e) => {
                const video = e.currentTarget;
                video.currentTime = Math.min(25.5, Math.max(0, (video.duration || 55) - 0.1));
                setTime(video.currentTime);
              }}
              style={{
                objectFit: "cover",
                objectPosition: `${((payload.state.format.keep_face_centered ? payload.face.x : 0.5) * 100) + (payload.state.format.pan_x || 0) / 8}% 40%`,
                transform: `scale(${(payload.state.format.zoom || 100) / 100})`,
              }}
            />
            {tab === "format" ? <div className="guide"><div className="tag">{payload.state.format.keep_face_centered ? "Face centered" : "Manual crop"} · {aspect}</div></div> : null}
            {snapX ? <div className="snap-guide" /> : null}
            <div
              className={"caption-layer" + (dragging ? " dragging" : "") + (active ? " has-caption" : "")
                + (Number((style as { caption_width?: number }).caption_width || 0) > 0 ? " fixed-width" : "")}
              ref={captionRef}
              style={{ left: `${(style.caption_x || 0.5) * 100}%`, top: `${(style.caption_y ?? 0.75) * 100}%` }}
              onPointerDown={onCaptionPointerDown}
              onPointerMove={onCaptionPointerMove}
              onPointerUp={onCaptionPointerUp}
              onPointerCancel={onCaptionPointerUp}
            >
              {active ? (
                <>
                  <div className="caption-line">
                    {(active.words || active.text.split(/\s+/)).map((word, i) => {
                      const start = active.word_starts?.[i] ?? active.start;
                      const spoken = style.preset !== "plain" && (style.preset === "word" ? time >= start && time < (active.word_starts?.[i + 1] ?? active.end) : time >= start);
                      const deva = /[\u0900-\u097F]/.test(word);
                      // italic serif only for highlight words, as in the approved captions
                      const emph = !deva && isHighlight(word, payload.state.script);
                      return (
                        <span
                          key={`${word}-${i}`}
                          className={`caption-word ${spoken ? "spoken" : ""} ${deva ? "deva" : ""} ${emph ? "emph" : ""}`}
                          data-spoken={spoken ? "1" : "0"}
                          style={{ color: spoken ? style.spoken_color : style.supporting_color }}
                        >
                          {style.transition_unit === "letter" ? [...word].map((ch, j) => <span key={j}>{ch}</span>) : word}
                        </span>
                      );
                    })}
                  </div>
                  <div className="drag-hint"><span className="ms sm">drag_indicator</span> Drag to move, corners resize</div>
                  {["nw", "ne", "sw", "se"].map((c) => (
                    <span
                      key={c}
                      className={"cap-handle " + c}
                      onPointerDown={onHandleDown}
                      onPointerMove={onHandleMove}
                      onPointerUp={onHandleUp}
                      onPointerCancel={onHandleUp}
                    />
                  ))}
                </>
              ) : null}
            </div>
          </div>
          <div className="playbar">
            <Tip label="Play or pause">
              <Button className="icon-sq" aria-label="Play or pause" style={{ width: 36, height: 36 }} onClick={() => toggle(videoRef.current)}><span className="ms">play_arrow</span></Button>
            </Tip>
            <div className="time">{fmtClock(time)} / {fmtTotal(payload.probe.duration)}</div>
            <Button className="fit-btn"><span className="ms sm">fit_screen</span> Fit</Button>
          </div>
        </section>
        <Inspector
          tab={tab}
          style={style}
          payload={payload}
          selectedCut={selectedCut}
          onTab={setTab}
          onStyle={(patch) => patchStyle(patch as Record<string, unknown>)}
          styleNow={styleNow}
          onStylePatch={patchStyle}
          onFormat={(patch) => save({ format: { ...payload.state.format, ...patch } })}
          onRestore={async () => { if (selectedCut != null) { await api.restoreCut(jobId, selectedCut); await reload(); } }}
          onKeep={async () => { if (selectedCut != null) { await api.keepCut(jobId, selectedCut); setToast("Cut kept"); } }}
          onPacing={async (patch) => { await api.pacing(jobId, { ...payload.state.pacing, ...patch }); await reload(); }}
        />
      </div>
      <Timeline
        payload={payload}
        captions={captions}
        cuts={mappedCuts}
        time={time}
        tab={tab}
        selectedCaption={selectedCaption}
        videoRef={videoRef}
        waveRef={waveRef}
        onUndo={async () => { await api.undo(jobId); await reload(); }}
        onRedo={async () => { await api.redo(jobId); await reload(); }}
        onSplit={async () => { await api.split(jobId, time); setToast("Clip split"); await reload(); }}
        onDelete={async () => { await api.remove(jobId); await reload(); }}
        onSeek={(t) => { if (videoRef.current) videoRef.current.currentTime = t; }}
        onSelectCaption={setSelectedCaption}
        onReload={reload}
        onToast={setToast}
      />
      {search.export ? (
        <ExportDialog
          payload={payload}
          mode={exportMode}
          onMode={setExportMode}
          onClose={() => navigate({ to: "/projects/$jobId", params: { jobId }, search: { tab, export: false } })}
          onExport={async () => {
            const result = await api.exportJob(jobId, exportMode, payload.state.script);
            window.location.href = mediaUrl(result.download);
          }}
        />
      ) : null}
    </>
  );
}
