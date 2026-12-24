import { mediaUrl } from "../../api/tenant";
import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, RefObject } from "react";
import type { Caption, CutItem, EditorPayload, InspectorTab } from "../../api/types";
import { fmtClock, stripStops } from "../../lib/format";
import { toggle } from "./helpers";

const ZOOMS = [1, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32];
const NICE_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800];
const MIN_LABEL_PX = 64;
const READABLE_CHIP_PX = 190;

function rulerLabel(t: number, step: number): string {
  const total = Math.max(0, t);
  const m = Math.floor(total / 60);
  const sec = total - m * 60;
  const ss = step < 1 ? sec.toFixed(1).padStart(4, "0") : String(Math.round(sec)).padStart(2, "0");
  return `${m}:${ss}`;
}

export function Timeline(props: {
  payload: EditorPayload;
  captions: Caption[];
  cuts: Array<CutItem & { t: number }>;
  time: number;
  tab: InspectorTab;
  selectedCaption: string | null;
  videoRef: RefObject<HTMLVideoElement | null>;
  waveRef: RefObject<HTMLCanvasElement | null>;
  onUndo: () => void;
  onRedo: () => void;
  onSplit: () => void;
  onDelete: () => void;
  onSeek: (t: number) => void;
  onSelectCaption: (id: string) => void;
}) {
  // The timeline opens zoomed so caption chips are wide enough to read, and the
  // visible window scrolls (wheel, or follows the playhead when it leaves the view).
  const lanesRef = useRef<HTMLDivElement>(null);
  const [trackPx, setTrackPx] = useState(1100);
  const caps = props.captions;
  const defaultZoomIdx = (() => {
    const dur = props.payload.probe.duration || 55;
    const visible = caps.filter((c) => c.visible !== false);
    const avg = visible.length ? dur / visible.length : dur / 20;
    const want = (READABLE_CHIP_PX * dur) / Math.max(0.2, avg) / Math.max(200, trackPx);
    let idx = 0;
    while (idx < ZOOMS.length - 1 && ZOOMS[idx] < want) idx++;
    return idx;
  })();
  const [zoomChoice, setZoomIdx] = useState<number | null>(null);
  const zoomIdx = zoomChoice ?? defaultZoomIdx;
  const zoom = ZOOMS[zoomIdx];
  const duration = props.payload.probe.duration || 55;
  const span = duration / zoom;
  const maxStart = Math.max(0, duration - span);
  const [viewStart, setViewStart] = useState<number | null>(null);
  const windowStart = zoom === 1 ? 0 : Math.min(Math.max(0, viewStart ?? props.time - span / 2), maxStart);
  useEffect(() => {
    const lanes = lanesRef.current;
    const track = lanes?.querySelector<HTMLElement>(".lane .track");
    if (!track) return;
    const ro = new ResizeObserver(() => setTrackPx(track.clientWidth || 1100));
    ro.observe(track);
    setTrackPx(track.clientWidth || 1100);
    return () => ro.disconnect();
  }, []);
  // keep the playhead in view while playing, without pinning it to the middle
  useEffect(() => {
    if (zoom === 1) return;
    if (props.time < windowStart || props.time > windowStart + span) {
      setViewStart(Math.min(maxStart, Math.max(0, props.time - span * 0.15)));
    }
  }, [props.time, zoom]);
  useEffect(() => {
    const lanes = lanesRef.current;
    if (!lanes) return;
    const onWheel = (e: WheelEvent) => {
      if (zoom === 1) return;
      const dx = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.shiftKey ? e.deltaY : 0;
      if (!dx) return;
      e.preventDefault();
      const track = lanes.querySelector<HTMLElement>(".lane .track");
      const w = track?.clientWidth || 1100;
      setViewStart(Math.min(maxStart, Math.max(0, windowStart + (dx / w) * span)));
    };
    lanes.addEventListener("wheel", onWheel, { passive: false });
    return () => lanes.removeEventListener("wheel", onWheel);
  }, [zoom, windowStart, span, maxStart]);
  const pct = (t: number) => ((t - windowStart) / span) * 100;
  const scrubbing = useRef(false);
  // a press on a caption chip selects it only if the pointer doesn't move; a drag scrubs
  const chipPress = useRef<{ chip: HTMLElement; x: number; moved: boolean } | null>(null);
  const suppressClick = useRef(false);

  const maxLabels = Math.max(2, Math.floor(trackPx / MIN_LABEL_PX));
  const step = NICE_STEPS.find((n) => span / n <= maxLabels) ?? NICE_STEPS[NICE_STEPS.length - 1];
  const ticks: number[] = [];
  for (let x = Math.ceil(windowStart / step) * step; x <= windowStart + span + 1e-6; x += step) ticks.push(x);

  const rulerScrub = useRef(false);
  function seekRuler(ruler: HTMLElement, clientX: number) {
    const ticksEl = ruler.querySelector(".ticks");
    if (!ticksEl) return;
    const r = ticksEl.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (clientX - r.left) / r.width));
    props.onSeek(Math.min(duration, windowStart + f * span));
  }
  function seekAt(clientX: number) {
    const lanes = lanesRef.current;
    const track = lanes?.querySelector<HTMLElement>(".lane .track");
    if (!track) return;
    const r = track.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (clientX - r.left) / r.width));
    props.onSeek(Math.min(duration, windowStart + f * span));
  }
  function onPointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const target = e.target as HTMLElement;
    if (target.closest(".name")) return;
    const chip = target.closest<HTMLElement>(".clip-cap");
    suppressClick.current = false;
    chipPress.current = chip ? { chip, x: e.clientX, moved: false } : null;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    scrubbing.current = !chip;
    if (!chip) seekAt(e.clientX);
  }
  function onPointerMove(e: ReactPointerEvent<HTMLDivElement>) {
    const press = chipPress.current;
    if (press && !press.moved && Math.abs(e.clientX - press.x) > 3) {
      press.moved = true;
      scrubbing.current = true;
    }
    if (scrubbing.current) seekAt(e.clientX);
  }
  function onPointerUp(e: ReactPointerEvent<HTMLDivElement>) {
    const press = chipPress.current;
    chipPress.current = null;
    if (press && !press.moved) {
      // a click selects the caption (pointer capture sends the click to the lanes, not the chip)
      const id = press.chip.getAttribute("data-cap-id");
      const cap = props.captions.find((c) => c.id === id);
      if (cap) { props.onSelectCaption(cap.id); props.onSeek(cap.start + 0.05); }
      try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ }
      return;
    }
    if (press && press.moved) suppressClick.current = true;
    if (!scrubbing.current) return;
    scrubbing.current = false;
    seekAt(e.clientX);
    try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ }
  }

  // keep the waveform in step with the visible window
  useEffect(() => {
    const canvas = props.waveRef.current;
    if (!canvas) return;
    const peaks = props.payload.waveform.peaks || [];
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 600;
    const h = canvas.clientHeight || 36;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#65615a";
    const n = peaks.length || 1;
    const cols = Math.max(1, Math.floor(w / 2));
    for (let i = 0; i < cols; i++) {
      const t = windowStart + ((i + 0.5) / cols) * span;
      const p = peaks[Math.min(n - 1, Math.max(0, Math.floor((t / duration) * n)))] || 0;
      const ph = Math.max(2, p * (h - 6));
      ctx.fillRect((i / cols) * w, (h - ph) / 2, Math.max(1, w / cols - 0.5), ph);
    }
  }, [props.payload, props.tab, windowStart, span, duration, zoomIdx]);

  const left = `${pct(props.time)}%`;
  const stripStyle = { position: "absolute" as const, top: 0, bottom: 0, left: `${(-windowStart / span) * 100}%`, width: `${(duration / span) * 100}%` };
  return (
    <footer className="timeline">
      <div className="transport">
        <div className="left">
          <button className="tbtn" type="button" onClick={props.onUndo}><span className="ms sm">undo</span></button>
          <button className="tbtn" type="button" onClick={props.onRedo}><span className="ms sm">redo</span></button>
          {props.tab === "cuts" ? <button className="split-btn" type="button" onClick={props.onSplit}><span className="ms sm">content_cut</span> Split</button> : <button className="tbtn" type="button" onClick={props.onSplit}><span className="ms sm">content_cut</span></button>}
        </div>
        <div className="mid">
          <button className="tbtn" type="button" onClick={() => props.onSeek(Math.max(0, props.time - 5))}><span className="ms sm">replay_5</span></button>
          <button className="tbtn" type="button" onClick={() => props.onSeek(Math.max(0, props.time - 1))}><span className="ms sm">skip_previous</span></button>
          <button className="tbtn play" type="button" onClick={() => toggle(props.videoRef.current)}><span className="ms sm">play_arrow</span></button>
          <button className="tbtn" type="button" onClick={() => props.onSeek(props.time + 1)}><span className="ms sm">skip_next</span></button>
          <button className="tbtn" type="button" onClick={() => props.onSeek(props.time + 5)}><span className="ms sm">forward_5</span></button>
        </div>
        <div className="right">
          <div className="zoom" aria-label="Timeline zoom">
            <button className="tbtn" type="button" title="Zoom out" disabled={zoomIdx === 0} onClick={() => setZoomIdx(Math.max(0, zoomIdx - 1))}><span className="ms sm">zoom_out</span></button>
            <span className="zoom-val">{zoom === 1 ? "Fit" : `${zoom}x`}</span>
            <button className="tbtn" type="button" title="Zoom in" disabled={zoomIdx === ZOOMS.length - 1} onClick={() => setZoomIdx(Math.min(ZOOMS.length - 1, zoomIdx + 1))}><span className="ms sm">zoom_in</span></button>
          </div>
          <button className="tbtn" type="button" onClick={props.onDelete}><span className="ms sm">delete</span></button>
          <button className="tbtn" type="button" title="Go to start" onClick={() => props.onSeek(0)}><span className="ms sm">fit_screen</span></button>
          <button className="tbtn" type="button"><span className="ms sm">more_horiz</span></button>
        </div>
      </div>
      <div className="ruler" onPointerDown={(e) => { if (e.button === 0 && !(e.target as HTMLElement).closest(".lab")) { e.currentTarget.setPointerCapture(e.pointerId); rulerScrub.current = true; seekRuler(e.currentTarget, e.clientX); } }} onPointerMove={(e) => { if (rulerScrub.current) seekRuler(e.currentTarget, e.clientX); }} onPointerUp={(e) => { if (!rulerScrub.current) return; rulerScrub.current = false; seekRuler(e.currentTarget, e.clientX); try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ } }}>
        <div className="lab">{fmtClock(props.time)}</div>
        <div className="ticks">{ticks.map((x) => <span key={x} style={{ position: "absolute", left: `${pct(x)}%` }}>{rulerLabel(x, step)}</span>)}</div>
      </div>
      <div className="lanes" ref={lanesRef} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}>
        <div className="lane caps"><div className="name"><span className="ms sm">subtitles</span>Captions</div>
          <div className="track">
            {props.captions.length === 0 ? <div className="caps-empty">No captions yet</div> : null}
            {props.captions.filter((c) => c.end >= windowStart && c.start <= windowStart + span).map((c) => {
              const text = stripStops(c.text || (c.words || []).join(" "));
              const px = ((c.end - c.start) / span) * trackPx;
              return (
                <div key={c.id} data-cap-id={c.id} className={`clip-cap ${c.id === props.selectedCaption ? "on" : ""}`} title={text} style={{ left: `${pct(c.start)}%`, width: `${Math.max(0.6, ((c.end - c.start) / span) * 100)}%` }} onClick={() => { if (suppressClick.current) { suppressClick.current = false; return; } props.onSelectCaption(c.id); props.onSeek(c.start + 0.05); }}>{px >= 44 ? text : ""}</div>
              );
            })}
          </div>
        </div>
        <div className="lane video"><div className="name"><span className="ms sm">videocam</span>Video</div>
          <div className="track">
            <div className="thumbstrip" style={stripStyle}><div className="thumbs">{props.payload.thumbs.map((th) => <img key={th.file} src={mediaUrl(`/api/projects/${encodeURIComponent(props.payload.project.id)}/media/${th.file}`)} alt="" draggable={false} />)}</div></div>
            <div className="trim l" /><div className="trim r" />
            {props.tab === "cuts" ? props.cuts.filter((c) => c.kind === "retake").map((c) => <div key={c.id} className="gap-label" style={{ left: `${pct(c.t)}%` }}>Retake -{Number(c.duration || 0).toFixed(1)} s</div>) : null}
          </div>
        </div>
        <div className="lane audio"><div className="name"><span className="ms sm">graphic_eq</span>Audio</div><div className="track"><canvas className="wave" ref={props.waveRef} /></div></div>
        <div className="playhead" data-time={props.time.toFixed(2)} style={{ left: `calc(104px + (100% - 104px) * ${((props.time - windowStart) / span).toFixed(5)})` }} />
      </div>
    </footer>
  );
}
