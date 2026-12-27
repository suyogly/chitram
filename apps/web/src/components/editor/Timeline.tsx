import { mediaUrl } from "../../api/tenant";
import { useEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, RefObject } from "react";
import { TimelineEngine } from "@techsquidtv/canvas-timeline/core";
import { Timeline as TL, TimelineProvider, TimecodeField } from "@techsquidtv/canvas-timeline/react";
import { api } from "../../api/client";
import { CanvasRenderer } from "@techsquidtv/canvas-timeline/renderer";
import type { TimelineRendererThemeInput } from "@techsquidtv/canvas-timeline/renderer";
import { fromSeconds, toSeconds } from "@techsquidtv/canvas-timeline/utils";
import "@techsquidtv/canvas-timeline/base.css";
import type { Caption, CutItem, EditorPayload, InspectorTab } from "../../api/types";
import { fmtClock, stripStops } from "../../lib/format";
import { toggle } from "./helpers";
import { Toolbar } from "@base-ui/react/toolbar";
import { Menu } from "@base-ui/react/menu";
import { Button, Tip } from "../ui";
import { ExternalAudioLane } from "./ExternalAudioLane";
import { mediaUrl as mediaUrl2 } from "../../api/tenant";

const ZOOMS = [1, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32];
const NICE_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800];
const MIN_LABEL_PX = 64;
const READABLE_CHIP_PX = 190;
const CAPTION_TRACK = "captions";
const CHIP_FONT = "500 13px Inter, sans-serif";
const CHIP_PAD_X = 8;

// Paper look for the canvas-drawn caption chips: cream chips, gold when selected.
const CHIP_THEME: TimelineRendererThemeInput = {
  colors: {
    background: "#f2ede3",
    clip: {
      bg: "#fcf9f4",
      bgSelected: "#fbf0ce",
      border: "#e2dcd0",
      borderSelected: "#fcbe11",
      text: "#1c1a17",
      textSelected: "#1c1a17",
    },
    track: { divider: "rgba(0,0,0,0)" },
  },
  fonts: { clip: CHIP_FONT },
  metrics: { rulerHeight: 0, trackHeight: 44, clipRadius: 10, clipInsetY: 2, clipLabelPaddingX: CHIP_PAD_X, trackDividerWidth: 0, borderWidth: 0 },
};

function rulerLabel(t: number, step: number): string {
  const total = Math.max(0, t);
  const m = Math.floor(total / 60);
  const sec = total - m * 60;
  const ss = step < 1 ? sec.toFixed(1).padStart(4, "0") : String(Math.round(sec)).padStart(2, "0");
  return `${m}:${ss}`;
}

let measureCtx: CanvasRenderingContext2D | null = null;
function textWidth(text: string): number {
  if (!measureCtx) measureCtx = document.createElement("canvas").getContext("2d");
  if (!measureCtx) return text.length * 7;
  measureCtx.font = CHIP_FONT;
  return measureCtx.measureText(text).width;
}

// Canvas text is clipped at the chip edge; shorten with an ellipsis like the DOM chips did.
function fitLabel(text: string, chipPx: number): string {
  if (chipPx < 44) return "";
  const avail = chipPx - CHIP_PAD_X * 2 - 2;
  if (textWidth(text) <= avail) return text;
  let lo = 0, hi = text.length;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (textWidth(text.slice(0, mid).trimEnd() + "…") <= avail) lo = mid; else hi = mid - 1;
  }
  return lo > 0 ? text.slice(0, lo).trimEnd() + "…" : "";
}

function captionText(c: Caption): string {
  return stripStops(c.text || (c.words || []).join(" "));
}

function buildCaptionTrack(captions: Caption[], selected: string | null, zoomScale: number, opts: { locked: boolean; height: number }) {
  return {
    id: CAPTION_TRACK,
    kind: "captions",
    selected: false,
    muted: false,
    visible: true,
    height: opts.height,
    locked: opts.locked,
    clips: captions.map((c) => {
      const start = Math.max(0, c.start);
      const end = Math.max(start + 0.001, c.end);
      return {
        id: c.id,
        sourceId: c.id,
        timelineStart: fromSeconds(start),
        timelineEnd: fromSeconds(end),
        sourceStart: fromSeconds(0),
        selected: c.id === selected,
        movable: !opts.locked,
        resizable: !opts.locked,
        label: fitLabel(captionText(c), (end - start) * zoomScale),
      };
    }),
  };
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
  onReload: () => Promise<unknown>;
  onToast: (msg: string) => void;
}) {
  const jobId = props.payload.project.id;
  const savedExtras = ((props.payload.state as unknown as { timeline?: TimelineExtras }).timeline || {}) as TimelineExtras;
  // Local copy of the timeline settings. It changes at once on a click, and the
  // server copy is only adopted when no save is waiting, so a slow reload of an
  // older save cannot undo a newer click.
  const [extras, setExtras] = useState<TimelineExtras>(savedExtras);
  const extrasRef = useRef(extras);
  const pendingSaves = useRef(0);
  const saveChain = useRef<Promise<unknown>>(Promise.resolve());
  const savedJson = JSON.stringify(savedExtras);
  useEffect(() => {
    if (pendingSaves.current === 0) {
      extrasRef.current = savedExtras;
      setExtras(savedExtras);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [savedJson]);
  const trackView = (id: string): TrackView => (extras.tracks || {})[id] || {};
  function saveExtras(patch: Partial<TimelineExtras> | ((cur: TimelineExtras) => Partial<TimelineExtras>)) {
    pendingSaves.current++;
    const run = async () => {
      const p = typeof patch === "function" ? patch(extrasRef.current) : patch;
      const next = { ...extrasRef.current, ...p };
      extrasRef.current = next;
      setExtras(next);
      try {
        await api.patch(jobId, { timeline: next } as never);
        await props.onReload();
      } catch (err) { props.onToast((err as Error).message); }
    };
    const done = saveChain.current.then(run, run).finally(() => { pendingSaves.current--; });
    saveChain.current = done;
    return done;
  }
  // The timeline opens zoomed so caption chips are wide enough to read, and the
  // visible window scrolls (wheel, or follows the playhead when it leaves the view).
  // Zoom, scroll and the caption chips live in the canvas-timeline engine; the
  // chips are painted by its canvas renderer.
  const lanesRef = useRef<HTMLDivElement>(null);
  const [trackPx, setTrackPx] = useState(1100);
  const caps = props.captions;
  const duration = props.payload.probe.duration || 55;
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

  const engine = useMemo(
    () => new TimelineEngine({ tracks: [], duration: fromSeconds(duration), zoomScale: 1, snapEnabled: true }),
    // one engine per timeline mount; duration changes are applied below
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  // bump to re-read engine viewport state (zoom, scroll) after it changes
  const [, setViewTick] = useState(0);
  useEffect(() => {
    const bump = () => setViewTick((n) => n + 1);
    const offs = [engine.on("render", bump), engine.on("zoom:change", bump), engine.on("scroll:change", bump)];
    return () => { offs.forEach((off) => { if (typeof off === "function") off(); }); };
  }, [engine]);

  const viewportW = engine.getState().viewportWidth || trackPx;
  const fitScale = viewportW / duration;
  const zoomScale = engine.zoomScale;
  const span = viewportW / zoomScale;
  const windowStart = engine.scrollLeft / zoomScale;
  const maxStart = Math.max(0, duration - span);

  useEffect(() => {
    engine.setDuration(fromSeconds(duration));
  }, [engine, duration]);

  useEffect(() => {
    const lanes = lanesRef.current;
    const track = lanes?.querySelector<HTMLElement>(".lane .track");
    if (!track) return;
    const ro = new ResizeObserver(() => setTrackPx(track.clientWidth || 1100));
    ro.observe(track);
    setTrackPx(track.clientWidth || 1100);
    return () => ro.disconnect();
  }, []);

  // apply the chosen zoom level (pixels per second = fit scale * zoom)
  const placedInitial = useRef(false);
  useEffect(() => {
    const w = trackPx;
    engine.setViewportWidth(w);
    const target = (w / duration) * zoom;
    if (Math.abs(engine.zoomScale - target) > 1e-6) engine.setZoomScale(target);
    if (!placedInitial.current && w > 0) {
      placedInitial.current = true;
      if (zoom !== 1) {
        const s = duration / zoom;
        const start = Math.min(Math.max(0, props.time - s / 2), Math.max(0, duration - s));
        engine.setScrollLeft(start * engine.zoomScale);
      }
    }
    if (zoom === 1) engine.setScrollLeft(0);
  }, [engine, zoom, trackPx, duration]);

  // keep the playhead in view while playing, without pinning it to the middle
  useEffect(() => {
    if (zoom === 1) return;
    const ws = engine.scrollLeft / engine.zoomScale;
    const s = (engine.getState().viewportWidth || trackPx) / engine.zoomScale;
    if (props.time < ws || props.time > ws + s) {
      const start = Math.min(Math.max(0, duration - s), Math.max(0, props.time - s * 0.15));
      engine.setScrollLeft(start * engine.zoomScale);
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
      const w = engine.getState().viewportWidth || trackPx;
      const s = w / engine.zoomScale;
      const ws = engine.scrollLeft / engine.zoomScale;
      const start = Math.min(Math.max(0, duration - s), Math.max(0, ws + (dx / w) * s));
      engine.setScrollLeft(start * engine.zoomScale);
    };
    lanes.addEventListener("wheel", onWheel, { passive: false });
    return () => lanes.removeEventListener("wheel", onWheel);
  }, [engine, zoom, trackPx, duration]);

  // caption chips: rebuild the engine track when captions, selection or zoom change
  const [fontTick, setFontTick] = useState(0);
  useEffect(() => {
    let alive = true;
    document.fonts?.ready.then(() => { if (alive) setFontTick((n) => n + 1); });
    return () => { alive = false; };
  }, []);
  const editingRef = useRef(false);
  const [editTick, setEditTick] = useState(0);
  const capLocked = !!trackView("captions").locked;
  const capHeight = trackView("captions").collapsed ? 22 : Math.max(28, Math.min(96, trackView("captions").height || 44));
  useEffect(() => {
    if (editingRef.current) return;
    if (engine.tracks.some((t: { id: string }) => t.id === CAPTION_TRACK)) engine.removeTrack(CAPTION_TRACK);
    if (props.captions.length) engine.addTrack(buildCaptionTrack(props.captions, props.selectedCaption, engine.zoomScale, { locked: capLocked, height: capHeight }));
    if (props.selectedCaption) { try { engine.selectClip(props.selectedCaption); } catch { /* not in engine */ } }
  }, [engine, props.captions, props.selectedCaption, zoomScale, trackPx, fontTick, editTick, capLocked, capHeight]);

  // edit policy: captions never overlap a neighbour, never leave the clip, never change track;
  // video-cutting commands are not offered and are refused if anything asks for them
  const captionsRef = useRef(props.captions);
  captionsRef.current = props.captions;
  useEffect(() => {
    const reject = (message: string) => ({ valid: false, reason: "policy-rejected" as const, message });
    const bounds = (clipId: string) => {
      const caps = captionsRef.current;
      const i = caps.findIndex((c) => c.id === clipId);
      const prev = i > 0 ? caps[i - 1] : null;
      const next = i >= 0 && i < caps.length - 1 ? caps[i + 1] : null;
      return { lo: prev ? prev.end : 0, hi: next ? next.start : duration };
    };
    engine.setEditPolicy({
      validateCommand: ({ command }) => (["split", "ripple-trim", "roll-trim", "slip", "slide", "insert", "overwrite", "delete-range", "lift-range", "delete-clips"].includes(command.type) ? reject("video cutting is not available here") : undefined),
      canPlaceClip: (ctx) => {
        const cmd = ctx.command as { type: string; clipId?: string; targetTrackId?: string };
        if (cmd.type !== "move" || !cmd.clipId || !ctx.clip) return undefined;
        if (cmd.targetTrackId && cmd.targetTrackId !== CAPTION_TRACK) return reject("captions stay on the caption track");
        const start = toSeconds((cmd as unknown as { startTime: Parameters<typeof toSeconds>[0] }).startTime);
        const len = toSeconds(ctx.clip.timelineEnd) - toSeconds(ctx.clip.timelineStart);
        const b = bounds(cmd.clipId);
        if (start < b.lo - 0.002 || start + len > b.hi + 0.002) return reject("captions cannot overlap");
        return undefined;
      },
      canTrimClip: (ctx) => {
        const cmd = ctx.command as { type: string; clipId: string; edge: "start" | "end"; newTime: Parameters<typeof toSeconds>[0] };
        if (cmd.type !== "trim" || !ctx.clip) return undefined;
        const t = toSeconds(cmd.newTime);
        const b = bounds(cmd.clipId);
        const s0 = toSeconds(ctx.clip.timelineStart), e0 = toSeconds(ctx.clip.timelineEnd);
        if (cmd.edge === "start" && (t < b.lo - 0.002 || t > e0 - 0.08)) return reject("caption start out of range");
        if (cmd.edge === "end" && (t > b.hi + 0.002 || t < s0 + 0.08)) return reject("caption end out of range");
        return undefined;
      },
    });
    engine.setSnapThresholdPixels(8);
  }, [engine, duration]);

  // after a caption move or trim is committed by the library, save the new caption times
  const saveChainRef = useRef<Promise<unknown>>(Promise.resolve());
  useEffect(() => {
    const offPreview = engine.on("edit:preview", () => { editingRef.current = true; });
    const offCommit = engine.on("edit:commit", () => {
      editingRef.current = false;
      const track = engine.tracks.find((t: { id: string }) => t.id === CAPTION_TRACK);
      if (!track) return;
      const caps = captionsRef.current;
      const changes = new Map<string, { start: number; end: number }>();
      for (const clip of track.clips as Array<{ id: string; timelineStart: Parameters<typeof toSeconds>[0]; timelineEnd: Parameters<typeof toSeconds>[0] }>) {
        const cap = caps.find((c) => c.id === clip.id);
        if (!cap) continue;
        const start = Math.round(toSeconds(clip.timelineStart) * 1000) / 1000;
        const end = Math.round(toSeconds(clip.timelineEnd) * 1000) / 1000;
        if (Math.abs(start - cap.start) > 0.002 || Math.abs(end - cap.end) > 0.002) changes.set(clip.id, { start, end });
      }
      if (!changes.size) { setEditTick((n) => n + 1); return; }
      const all = props.payload.state.captions;
      const script = props.payload.state.script;
      const movedGroups = new Map<number, { ds: number; start: number; end: number }>();
      const retimed = (c: Caption): Caption => {
        const ch = changes.get(c.id);
        if (!ch) return c;
        const ds = ch.start - c.start;
        if (c.group != null) movedGroups.set(c.group, { ds, start: ch.start, end: ch.end });
        const ws = (c.word_starts || []).map((w) => Math.round(Math.min(Math.max(w + ds, ch.start), ch.end) * 1000) / 1000);
        return { ...c, start: ch.start, end: ch.end, word_starts: ws };
      };
      const nextCaps: Record<string, Caption[]> = {};
      for (const [version, list] of Object.entries(all)) {
        if (version === script) nextCaps[version] = list.map(retimed);
        else nextCaps[version] = list;
      }
      // keep the other script's captions on the same groups in step
      for (const [version, list] of Object.entries(nextCaps)) {
        if (version === script) continue;
        nextCaps[version] = list.map((c) => {
          const m = c.group != null ? movedGroups.get(c.group) : undefined;
          if (!m) return c;
          const ws = (c.word_starts || []).map((w) => Math.round(Math.min(Math.max(w + m.ds, m.start), m.end) * 1000) / 1000);
          return { ...c, start: m.start, end: m.end, word_starts: ws };
        });
      }
      saveChainRef.current = saveChainRef.current
        .then(() => api.patch(jobId, { captions: nextCaps } as never))
        .then(() => props.onReload())
        .catch((err: Error) => props.onToast(err.message))
        .finally(() => setEditTick((n) => n + 1));
    });
    const offSelect = engine.on("clip:select", () => {
      const ids = engine.getSelectedClipIds();
      if (ids.length === 1 && ids[0] !== props.selectedCaption && captionsRef.current.some((c) => c.id === ids[0])) props.onSelectCaption(ids[0]);
    });
    return () => { offPreview?.(); offCommit?.(); offSelect?.(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [engine, jobId]);

  // library playhead scrub (ruler scrub area, playhead handle) moves the video
  useEffect(() => {
    const off = engine.on("playhead:scrub", (t: Parameters<typeof toSeconds>[0]) => {
      const secs = Math.min(duration, Math.max(0, toSeconds(t)));
      const v = props.videoRef.current;
      if (v && Math.abs(v.currentTime - secs) > 0.005) v.currentTime = secs;
    });
    return () => { off?.(); };
  }, [engine, duration]);

  // markers, in/out and snapping restored from the saved timeline extras
  const restoredRef = useRef(false);
  const restoringRef = useRef(false);
  const markerKey = (list: Array<{ time: number; label?: string }> | undefined) =>
    JSON.stringify((list || []).map((m) => [Math.round(m.time * 1000) / 1000, m.label || ""]).sort((a, b) => Number(a[0]) - Number(b[0])));
  useEffect(() => {
    const saved = extrasRef.current;
    const engineMarkers = (engine.markers as Array<{ id: string; time: Parameters<typeof toSeconds>[0]; label?: string }>).map((m) => ({ time: toSeconds(m.time), label: m.label }));
    restoringRef.current = true;
    // The library gives every added marker a new id, so compare markers by time
    // and label. Re-adding unchanged markers changed their ids, which saved them
    // again and reloaded them again, over and over.
    if (markerKey(engineMarkers) !== markerKey(saved.markers)) {
      for (const m of engine.markers as Array<{ id: string }>) engine.removeMarker(m.id);
      for (const m of saved.markers || []) engine.addMarker(fromSeconds(m.time), m.label);
    }
    const st = engine.getState() as { inPoint?: Parameters<typeof toSeconds>[0]; outPoint?: Parameters<typeof toSeconds>[0] };
    const curIn = st.inPoint ? Math.round(toSeconds(st.inPoint) * 1000) / 1000 : null;
    const curOut = st.outPoint ? Math.round(toSeconds(st.outPoint) * 1000) / 1000 : null;
    if (curIn !== (saved.in_point ?? null) || curOut !== (saved.out_point ?? null)) {
      engine.clearInOutPoints();
      if (saved.in_point != null) engine.setInPoint(fromSeconds(saved.in_point));
      if (saved.out_point != null) engine.setOutPoint(fromSeconds(saved.out_point));
    }
    if (engine.isSnappingEnabled !== (saved.snap !== false)) engine.setSnappingEnabled(saved.snap !== false);
    restoringRef.current = false;
    restoredRef.current = true;
    setMarkerTick((n) => n + 1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [engine, JSON.stringify([extras.markers, extras.in_point, extras.out_point, extras.snap])]);
  const [markerTick, setMarkerTick] = useState(0);
  useEffect(() => {
    const save = () => {
      if (!restoredRef.current || restoringRef.current) return;
      const st = engine.getState() as { inPoint?: Parameters<typeof toSeconds>[0]; outPoint?: Parameters<typeof toSeconds>[0] };
      const markers = (engine.markers as Array<{ id: string; time: Parameters<typeof toSeconds>[0]; label?: string }>).map((m) => ({ id: m.id, time: Math.round(toSeconds(m.time) * 1000) / 1000, label: m.label }));
      const inP = st.inPoint ? Math.round(toSeconds(st.inPoint) * 1000) / 1000 : null;
      const outP = st.outPoint ? Math.round(toSeconds(st.outPoint) * 1000) / 1000 : null;
      const cur = extrasRef.current;
      const sameMarkers = markerKey(cur.markers) === markerKey(markers) && (cur.markers || []).length === markers.length;
      if (sameMarkers && (cur.in_point ?? null) === inP && (cur.out_point ?? null) === outP && (cur.snap !== false) === engine.isSnappingEnabled) { setMarkerTick((n) => n + 1); return; }
      void saveExtras((latest) => ({ markers: sameMarkers ? latest.markers : markers, in_point: inP, out_point: outP, snap: engine.isSnappingEnabled }));
    };
    const offs = [engine.on("marker:add", save), engine.on("marker:remove", save), engine.on("marker:update", save), engine.on("state:settled", save), engine.on("snap:change", save)];
    return () => { offs.forEach((off) => off?.()); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [engine]);
  void markerTick;

  // playback speed and loop (loop plays the in/out range when one is set)
  const rate = extras.playback_rate || 1;
  const loop = !!extras.loop;
  const loopRef = useRef({ on: loop, a: extras.in_point ?? null, b: extras.out_point ?? null });
  loopRef.current = { on: loop, a: extras.in_point ?? null, b: extras.out_point ?? null };
  useEffect(() => {
    const v = props.videoRef.current;
    if (v) v.playbackRate = rate;
    engine.setPlaybackRate(rate);
  }, [rate, props.videoRef, engine, props.payload]);
  // Loop plays the saved in/out range (whole clip when a point is not set).
  useEffect(() => {
    const v = props.videoRef.current;
    if (!v) return;
    const check = () => {
      const L = loopRef.current;
      if (!L.on) return;
      const a = L.a ?? 0;
      const b = L.b ?? duration;
      if (b - a < 0.1) return;
      if (v.ended || (!v.paused && v.currentTime >= b - 0.02) || (!v.paused && v.currentTime < a - 0.05 && L.a != null)) {
        v.currentTime = a;
        if (v.paused) void v.play().catch(() => undefined);
      }
    };
    const id = window.setInterval(check, 40);
    v.addEventListener("timeupdate", check);
    v.addEventListener("ended", check);
    return () => { window.clearInterval(id); v.removeEventListener("timeupdate", check); v.removeEventListener("ended", check); };
  }, [duration, props.videoRef]);

  // external audio preview: follows the video
  const ext = extras.external_audio || null;
  const extRef = useRef(ext);
  extRef.current = ext;
  const extAudioRef = useRef<HTMLAudioElement>(null);
  const extMutedByTrack = !!trackView("external").muted;
  useEffect(() => {
    const v = props.videoRef.current;
    const a = extAudioRef.current;
    if (!v || !a || !ext) return;
    const sync = () => {
      const e = extRef.current;
      if (!e) return;
      const len = e.source_end - e.source_start;
      const inside = v.currentTime >= e.start && v.currentTime < e.start + len;
      const want = e.source_start + (v.currentTime - e.start);
      a.volume = Math.max(0, Math.min(1, e.volume));
      a.muted = !!e.muted || extMutedByTrack;
      a.playbackRate = v.playbackRate;
      if (!inside || v.paused || v.ended) { if (!a.paused) a.pause(); if (inside && Math.abs(a.currentTime - want) > 0.05) a.currentTime = want; return; }
      if (Math.abs(a.currentTime - want) > 0.2) a.currentTime = want;
      if (a.paused) a.play().catch(() => undefined);
    };
    sync();
    const id = window.setInterval(sync, 120);
    v.addEventListener("play", sync); v.addEventListener("pause", sync); v.addEventListener("seeked", sync); v.addEventListener("ratechange", sync);
    return () => { window.clearInterval(id); v.removeEventListener("play", sync); v.removeEventListener("pause", sync); v.removeEventListener("seeked", sync); v.removeEventListener("ratechange", sync); a.pause(); };
  }, [ext, extMutedByTrack, props.videoRef]);
  const extFileRef = useRef<HTMLInputElement>(null);
  async function addExternalAudio(file: File | undefined) {
    if (!file) return;
    try {
      await api.uploadExternalAudio(jobId, file);
      await props.onReload();
      props.onToast("External audio added");
    } catch (err) { props.onToast((err as Error).message); }
  }
  function saveExternal(patch: Partial<ExternalAudio>) {
    const e = extRef.current;
    if (!e) return;
    void saveExtras({ external_audio: { ...e, ...patch } });
  }

  // playhead in the engine follows the video
  useEffect(() => {
    engine.updatePlayhead(fromSeconds(Math.min(duration, Math.max(0, props.time))));
  }, [engine, props.time, duration]);

  function persistMarkers() {
    window.setTimeout(() => {
      const st = engine.getState() as { inPoint?: Parameters<typeof toSeconds>[0]; outPoint?: Parameters<typeof toSeconds>[0] };
      const markers = (engine.markers as Array<{ id: string; time: Parameters<typeof toSeconds>[0]; label?: string }>).map((m) => ({ id: m.id, time: Math.round(toSeconds(m.time) * 1000) / 1000, label: m.label }));
      void saveExtras({ markers, in_point: st.inPoint ? Math.round(toSeconds(st.inPoint) * 1000) / 1000 : null, out_point: st.outPoint ? Math.round(toSeconds(st.outPoint) * 1000) / 1000 : null, snap: engine.isSnappingEnabled });
    }, 0);
  }
  const [extSelected, setExtSelected] = useState(false);
  const TRACK_IDS = ["captions", "video", "audio", "external"];
  const order = (extras.track_order && extras.track_order.length === 4 ? extras.track_order : TRACK_IDS);
  const orderOf = (id: string) => Math.max(0, order.indexOf(id));
  function setTrackView(id: string, patch: TrackView) {
    void saveExtras({ tracks: { ...(extrasRef.current.tracks || {}), [id]: { ...((extrasRef.current.tracks || {})[id] || {}), ...patch } } });
  }
  function moveTrack(id: string, dir: number) {
    const cur = [...((extrasRef.current.track_order && extrasRef.current.track_order.length === 4) ? extrasRef.current.track_order : TRACK_IDS)];
    const i = cur.indexOf(id), j = i + dir;
    if (i < 0 || j < 0 || j >= cur.length) return;
    [cur[i], cur[j]] = [cur[j], cur[i]];
    void saveExtras({ track_order: cur });
  }
  const timeRef = useRef(props.time);
  timeRef.current = props.time;
  const seekRef = useRef(props.onSeek);
  seekRef.current = props.onSeek;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && t.closest && t.closest("input, textarea, select, [contenteditable]:not([contenteditable=\"false\"])")) return;
      const key = e.key;
      if (key === "m" || key === "M") {
        if (e.shiftKey) return;
        e.preventDefault();
        const at = props.videoRef.current ? props.videoRef.current.currentTime : timeRef.current;
        engine.addMarker(fromSeconds(Math.round(at * 1000) / 1000), "M" + ((engine.markers as unknown[]).length + 1));
      } else if (key === "ArrowRight" || key === "ArrowLeft") {
        if (t && t.closest && t.closest("[role=slider], [role=listbox], [role=menu]")) return;
        e.preventDefault();
        const at = props.videoRef.current ? props.videoRef.current.currentTime : timeRef.current;
        const step = e.shiftKey ? 1 : 1 / 30;
        seekRef.current(Math.min(duration, Math.max(0, at + (key === "ArrowRight" ? step : -step))));
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [engine, duration, props.videoRef]);
  const keyboardHandlers = {
    togglePlayback: () => { toggle(props.videoRef.current); return { ok: true as const }; },
    stepBackward: () => { props.onSeek(Math.max(0, props.time - 1 / 30)); return { ok: true as const }; },
    stepForward: () => { props.onSeek(Math.min(duration, props.time + 1 / 30)); return { ok: true as const }; },
    zoomIn: () => { setZoomIdx((z) => Math.min(ZOOMS.length - 1, (z ?? zoomIdx) + 1)); return { ok: true as const }; },
    zoomOut: () => { setZoomIdx((z) => Math.max(0, (z ?? zoomIdx) - 1)); return { ok: true as const }; },
  };
  const pct = (t: number) => ((t - windowStart) / span) * 100;
  const scrubbing = useRef(false);
  // a press on a caption chip selects it only if the pointer doesn't move; a drag scrubs
  const capPress = useRef<{ id: string; x: number } | null>(null);
  const chipPress = useRef<{ id: string; x: number; moved: boolean } | null>(null);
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
  function seekTicks(ticksEl: HTMLElement, clientX: number) {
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
  function chipAt(clientX: number, clientY: number): string | null {
    const lanes = lanesRef.current;
    const track = lanes?.querySelector<HTMLElement>(".lane.caps .track");
    if (!track) return null;
    const r = track.getBoundingClientRect();
    if (clientY < r.top || clientY > r.bottom || clientX < r.left || clientX > r.right) return null;
    const t = windowStart + ((clientX - r.left) / r.width) * span;
    // ask the canvas-timeline engine which chip is under the pointer
    const hit = engine.geometry.getClipAtPoint({ x: clientX - r.left, y: clientY - r.top, rulerHeight: 0, trackHeight: 44 });
    if (hit && hit.track.id === CAPTION_TRACK) return hit.clip.id;
    const cap = props.captions.find((c) => t >= c.start && t <= c.end);
    return cap ? cap.id : null;
  }
  function onPointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const target = e.target as HTMLElement;
    if (target.closest(".name") || target.closest(".cap-interaction") || target.closest(".ext-audio-canvas") || target.closest(".ext-add") || target.closest(".ext-controls") || target.closest(".track-ctl")) return;
    const chipId = chipAt(e.clientX, e.clientY);
    suppressClick.current = false;
    chipPress.current = chipId ? { id: chipId, x: e.clientX, moved: false } : null;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    scrubbing.current = !chipId;
    if (!chipId) seekAt(e.clientX);
  }
  function onPointerMove(e: ReactPointerEvent<HTMLDivElement>) {
    const press = chipPress.current;
    if (press && !press.moved && Math.abs(e.clientX - press.x) > 3) {
      press.moved = true;
      scrubbing.current = true;
    }
    if (scrubbing.current) seekAt(e.clientX);
  }
  function selectChip(id: string) {
    const cap = props.captions.find((c) => c.id === id);
    if (cap) { props.onSelectCaption(cap.id); props.onSeek(cap.start + 0.05); }
  }
  function onPointerUp(e: ReactPointerEvent<HTMLDivElement>) {
    const press = chipPress.current;
    chipPress.current = null;
    if (press && !press.moved) {
      // a click selects the caption (pointer capture sends the click to the lanes, not the chip)
      selectChip(press.id);
      try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ }
      return;
    }
    if (press && press.moved) suppressClick.current = true;
    if (!scrubbing.current) return;
    scrubbing.current = false;
    seekAt(e.clientX);
    try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ }
  }
  function onLanesClick(e: React.MouseEvent<HTMLDivElement>) {
    if (suppressClick.current) { suppressClick.current = false; return; }
    // keyboard activation (Enter/Space) arrives as a click with detail 0
    if (e.detail !== 0) return;
    const chip = (e.target as HTMLElement).closest<HTMLElement>("[data-cap-id]");
    const id = chip?.getAttribute("data-cap-id");
    if (id) selectChip(id);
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

  useEffect(() => {
    const v = props.videoRef.current;
    if (v) v.muted = !!trackView("audio").muted;
  }, [extras.tracks, props.videoRef, props.payload]);
  const stripStyle = { position: "absolute" as const, top: 0, bottom: 0, left: `${(-windowStart / span) * 100}%`, width: `${(duration / span) * 100}%` };
  void fitScale;
  void toSeconds;
  return (
    <TimelineProvider engine={engine}>
    <TL.KeyboardScope className="tl-keys" label="Timeline shortcuts" commandHandlers={keyboardHandlers} bindings={{ togglePlayback: [{ key: "Space" }], setInPoint: [{ key: "I" }], setOutPoint: [{ key: "O" }], toggleSnapping: [{ key: "S" }] }}>
    <footer className="timeline" data-timeline="canvas-timeline">
      <Toolbar.Root className="transport" aria-label="Timeline controls">
        <Toolbar.Group className="left">
          <Tip label="Undo"><Toolbar.Button className="tbtn" aria-label="Undo" onClick={props.onUndo}><span className="ms sm">undo</span></Toolbar.Button></Tip>
          <Tip label="Redo"><Toolbar.Button className="tbtn" aria-label="Redo" onClick={props.onRedo}><span className="ms sm">redo</span></Toolbar.Button></Tip>
          {props.tab === "cuts" ? <Toolbar.Button className="split-btn" onClick={props.onSplit}><span className="ms sm">content_cut</span> Split</Toolbar.Button> : <Tip label="Split at the playhead"><Toolbar.Button className="tbtn" aria-label="Split at the playhead" onClick={props.onSplit}><span className="ms sm">content_cut</span></Toolbar.Button></Tip>}
        </Toolbar.Group>
        <Toolbar.Group className="mid">
          <Tip label="Back 5 seconds"><Toolbar.Button className="tbtn" aria-label="Back 5 seconds" onClick={() => props.onSeek(Math.max(0, props.time - 5))}><span className="ms sm">replay_5</span></Toolbar.Button></Tip>
          <Tip label="Back 1 second"><Toolbar.Button className="tbtn" aria-label="Back 1 second" onClick={() => props.onSeek(Math.max(0, props.time - 1))}><span className="ms sm">skip_previous</span></Toolbar.Button></Tip>
          <Tip label="Play or pause"><Toolbar.Button className="tbtn play" aria-label="Play or pause" onClick={() => toggle(props.videoRef.current)}><span className="ms sm">play_arrow</span></Toolbar.Button></Tip>
          <Tip label="Forward 1 second"><Toolbar.Button className="tbtn" aria-label="Forward 1 second" onClick={() => props.onSeek(props.time + 1)}><span className="ms sm">skip_next</span></Toolbar.Button></Tip>
          <Tip label="Forward 5 seconds"><Toolbar.Button className="tbtn" aria-label="Forward 5 seconds" onClick={() => props.onSeek(props.time + 5)}><span className="ms sm">forward_5</span></Toolbar.Button></Tip>
        </Toolbar.Group>
        <Toolbar.Group className="tl-tools" aria-label="Timeline tools">
          <TimecodeField.Root className="tl-timecode" ariaLabel="Playhead time" value={props.time} duration={duration} onCommit={(secs: number) => props.onSeek(Math.min(duration, Math.max(0, secs)))} />
          <Tip label="Add marker at the playhead (M)"><Toolbar.Button className="tbtn" aria-label="Add marker" onClick={() => { engine.addMarker(fromSeconds(props.time), "M" + ((engine.markers as unknown[]).length + 1)); }}><span className="ms sm">bookmark_add</span></Toolbar.Button></Tip>
          <Tip label="Set in point (I)"><Toolbar.Button className="tbtn txt" aria-label="Set in point" onClick={() => { engine.setInPoint(fromSeconds(props.time)); persistMarkers(); }}>In</Toolbar.Button></Tip>
          <Tip label="Set out point (O)"><Toolbar.Button className="tbtn txt" aria-label="Set out point" onClick={() => { engine.setOutPoint(fromSeconds(props.time)); persistMarkers(); }}>Out</Toolbar.Button></Tip>
          <Tip label="Clear in and out points"><Toolbar.Button className="tbtn txt" aria-label="Clear in and out points" onClick={() => { engine.clearInOutPoints(); persistMarkers(); }}>Clear</Toolbar.Button></Tip>
          <Tip label="Loop playback"><Toolbar.Button className={"tbtn" + (loop ? " on" : "")} aria-label="Loop playback" aria-pressed={loop} onClick={() => void saveExtras((cur) => ({ loop: !cur.loop }))}><span className="ms sm">repeat</span></Toolbar.Button></Tip>
          <Tip label="Snapping (S)"><Toolbar.Button className={"tbtn" + (extras.snap !== false ? " on" : "")} aria-label="Snapping" aria-pressed={extras.snap !== false} onClick={() => { const next = extrasRef.current.snap === false; engine.setSnappingEnabled(next); void saveExtras({ snap: next }); }}><span className="ms sm">magnet</span></Toolbar.Button></Tip>
          <label className="tl-speed" title="Playback speed">
            <span className="ms sm">speed</span>
            <select aria-label="Playback speed" value={String(rate)} onChange={(e) => void saveExtras({ playback_rate: Number(e.target.value) })}>
              {[0.5, 0.75, 1, 1.25, 1.5, 2].map((r) => <option key={r} value={String(r)}>{r}x</option>)}
            </select>
          </label>
          <Tip label={ext ? "Replace external audio" : "Add external audio"}><Toolbar.Button className="tbtn" aria-label="Add external audio" onClick={() => extFileRef.current?.click()}><span className="ms sm">library_music</span></Toolbar.Button></Tip>
          <input ref={extFileRef} type="file" accept="audio/*,.mp3,.wav,.m4a,.aac,.ogg,.opus,.flac,.webm" hidden onChange={(e) => { void addExternalAudio(e.target.files?.[0]); e.target.value = ""; }} />
        </Toolbar.Group>
        <Toolbar.Group className="right">
          <div className="zoom" aria-label="Timeline zoom">
            <Tip label="Zoom out"><Toolbar.Button className="tbtn" aria-label="Zoom out" disabled={zoomIdx === 0} onClick={() => setZoomIdx(Math.max(0, zoomIdx - 1))}><span className="ms sm">zoom_out</span></Toolbar.Button></Tip>
            <span className="zoom-val">{zoom === 1 ? "Fit" : `${zoom}x`}</span>
            <Tip label="Zoom in"><Toolbar.Button className="tbtn" aria-label="Zoom in" disabled={zoomIdx === ZOOMS.length - 1} onClick={() => setZoomIdx(Math.min(ZOOMS.length - 1, zoomIdx + 1))}><span className="ms sm">zoom_in</span></Toolbar.Button></Tip>
          </div>
          <Tip label="Delete"><Toolbar.Button className="tbtn" aria-label="Delete" onClick={props.onDelete}><span className="ms sm">delete</span></Toolbar.Button></Tip>
          <Tip label="Go to start"><Toolbar.Button className="tbtn" aria-label="Go to start" onClick={() => props.onSeek(0)}><span className="ms sm">fit_screen</span></Toolbar.Button></Tip>
          <Menu.Root>
            <Tip label="More timeline options">
              <Menu.Trigger className="tbtn" aria-label="More timeline options"><span className="ms sm">more_horiz</span></Menu.Trigger>
            </Tip>
            <Menu.Portal>
              <Menu.Positioner sideOffset={6} align="end" className="menu-positioner">
                <Menu.Popup className="menu">
                  <Menu.Item className="menu-item" onClick={() => setZoomIdx(0)}>Fit whole clip</Menu.Item>
                  <Menu.Item className="menu-item" onClick={() => props.onSeek(0)}>Go to start</Menu.Item>
                </Menu.Popup>
              </Menu.Positioner>
            </Menu.Portal>
          </Menu.Root>
        </Toolbar.Group>
      </Toolbar.Root>
      <div className="ruler">
        <div className="lab">
          <TimecodeField.Root className="tl-timecode small" ariaLabel="Current time" value={props.time} duration={duration} onCommit={(secs: number) => props.onSeek(Math.min(duration, Math.max(0, secs)))} />
        </div>
        <div className="ticks" onPointerDown={(e) => { if (e.button === 0) { e.currentTarget.setPointerCapture(e.pointerId); rulerScrub.current = true; seekTicks(e.currentTarget, e.clientX); } }} onPointerMove={(e) => { if (rulerScrub.current) seekTicks(e.currentTarget, e.clientX); }} onPointerUp={(e) => { if (!rulerScrub.current) return; rulerScrub.current = false; seekTicks(e.currentTarget, e.clientX); try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ } }} onDoubleClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); const f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); engine.addMarker(fromSeconds(windowStart + f * span), "M" + ((engine.markers as unknown[]).length + 1)); }}>
          {ticks.map((x) => <span key={x} style={{ position: "absolute", left: pct(x) + "%" }}>{rulerLabel(x, step)}</span>)}
          <TL.PlayheadArea className="tl-playhead-area" onDoubleClick={(t: Parameters<typeof toSeconds>[0]) => { engine.addMarker(t, "M" + ((engine.markers as unknown[]).length + 1)); }} />
          <TL.RangeSelector className="tl-range" min={0} max={duration} snap={extras.snap !== false} />
          {(engine.markers as Array<{ id: string; time: Parameters<typeof toSeconds>[0]; label?: string }>).map((m) => {
            const t = toSeconds(m.time);
            if (t < windowStart - 0.01 || t > windowStart + span + 0.01) return null;
            return <button key={m.id} type="button" className="tl-marker" data-marker-id={m.id} title={(m.label || "Marker") + " at " + fmtClock(t) + " (click to go there, double-click to remove)"} style={{ left: pct(t) + "%" }} onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); props.onSeek(t); }} onDoubleClick={(e) => { e.stopPropagation(); engine.removeMarker(m.id); }}><span>{m.label || ""}</span></button>;
          })}
          <TL.PlayheadGrabber className="tl-playhead-grabber" style={{ left: (pct(props.time)) + "%" }} />
        </div>
      </div>
      <div className="lanes" ref={lanesRef} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp} onClick={onLanesClick}>
        <div className="lane caps" style={{ order: orderOf("captions"), display: trackView("captions").collapsed ? undefined : undefined }}><div className="name"><span className="ms sm">subtitles</span><span className="tname">{trackView("captions").name || "Captions"}</span><TrackMenu id="captions" label="Captions" view={trackView("captions")} onSet={(patch) => setTrackView("captions", patch)} onMove={(dir) => moveTrack("captions", dir)} /></div>
          <div className="track">
            {props.captions.length === 0 ? <div className="caps-empty">No captions yet</div> : null}
            <div className="canvas-caps" aria-hidden="false">
              <CanvasRenderer showRulerLabels={false} showInOutPoints={false} showSnapLines={false} showClipDropFeedback={false} theme={CHIP_THEME} onRenderError={(err) => console.warn("canvas timeline:", err.reason, err.message)} />
            </div>
            {trackView("captions").hidden ? <div className="caps-empty">Captions track hidden</div> : (
              <TL.ClipInteractionLayer className="cap-interaction" rulerHeight={0} trackHeight={capHeight} keyboardNavigation getClipAriaLabel={(clip: { label?: string }) => clip.label || "Caption"} onPointerUp={(e: ReactPointerEvent<HTMLDivElement>) => {
                // a click (no drag) on a caption selects it and seeks to its start, as before
                const press = capPress.current;
                capPress.current = null;
                if (!press || Math.abs(e.clientX - press.x) > 3) return;
                const cap = props.captions.find((c) => c.id === press.id);
                if (cap) { props.onSelectCaption(cap.id); props.onSeek(cap.start + 0.05); }
              }} onPointerDown={(e: ReactPointerEvent<HTMLDivElement>) => {
                const track = (e.currentTarget as HTMLElement).getBoundingClientRect();
                const hit = engine.geometry.getClipAtPoint({ x: e.clientX - track.left, y: e.clientY - track.top, rulerHeight: 0, trackHeight: capHeight });
                capPress.current = hit ? { id: hit.clip.id, x: e.clientX } : null;
              }} />
            )}
            {props.captions.map((c) => (
              <Button key={c.id} data-cap-id={c.id} className="cap-hit" tabIndex={-1} aria-label={captionText(c)} aria-pressed={c.id === props.selectedCaption} />
            ))}
          </div>
        </div>
        <div className="lane video" style={{ order: orderOf("video") }}><div className="name"><span className="ms sm">videocam</span><span className="tname">{trackView("video").name || "Video"}</span><TrackMenu id="video" label="Video" view={trackView("video")} onSet={(patch) => setTrackView("video", patch)} onMove={(dir) => moveTrack("video", dir)} /></div>
          <div className="track">
            <div className="thumbstrip" style={stripStyle}><div className="thumbs">{props.payload.thumbs.map((th) => <img key={th.file} src={mediaUrl(`/api/projects/${encodeURIComponent(props.payload.project.id)}/media/${th.file}`)} alt="" draggable={false} />)}</div></div>
            <div className="trim l" /><div className="trim r" />
            {props.tab === "cuts" ? props.cuts.filter((c) => c.kind === "retake").map((c) => <div key={c.id} className="gap-label" style={{ left: `${pct(c.t)}%` }}>Retake -{Number(c.duration || 0).toFixed(1)} s</div>) : null}
          </div>
        </div>
        <div className="lane audio" style={{ order: orderOf("audio") }}><div className="name"><span className="ms sm">graphic_eq</span><span className="tname">{trackView("audio").name || "Audio"}</span><TrackMenu id="audio" label="Audio" view={trackView("audio")} onSet={(patch) => setTrackView("audio", patch)} onMove={(dir) => moveTrack("audio", dir)} /></div><div className="track" style={{ height: trackView("audio").collapsed ? 14 : (trackView("audio").height || 36), opacity: trackView("audio").hidden ? 0.25 : 1 }}><canvas className="wave" ref={props.waveRef} /></div></div>
<div className="lane external" style={{ order: orderOf("external") }}><div className="name"><span className="ms sm">library_music</span><span className="tname">{trackView("external").name || "External audio"}</span><TrackMenu id="external" label="External audio" view={trackView("external")} onSet={(patch) => setTrackView("external", patch)} onMove={(dir) => moveTrack("external", dir)} /></div>
  <div className="track ext-track" style={{ height: trackView("external").collapsed ? 16 : (trackView("external").height || 36), opacity: trackView("external").hidden ? 0.3 : 1 }}>
    {ext && !trackView("external").hidden ? <ExternalAudioLane audio={ext} duration={duration} width={trackPx} zoomScale={zoomScale} scrollLeft={engine.scrollLeft} snap={extras.snap !== false} locked={!!trackView("external").locked} height={trackView("external").collapsed ? 16 : (trackView("external").height || 36)} selected={extSelected} onSelect={() => setExtSelected(true)} onChange={saveExternal} /> : null}
    {!ext ? <button type="button" className="ext-add" onClick={() => extFileRef.current?.click()}>+ Add external audio</button> : null}
    {ext && trackView("external").hidden ? <div className="caps-empty">External audio hidden</div> : null}
  </div>
</div>
{ext ? <div className="ext-controls" style={{ order: 99 }}>
  <span className="ext-name" title={ext.name}>{ext.name}</span>
  <label>Volume <input aria-label="External audio volume" type="range" min={0} max={1.5} step={0.05} value={ext.volume} onChange={(e) => saveExternal({ volume: Number(e.target.value) })} /> <span>{Math.round(ext.volume * 100)}%</span></label>
  <button type="button" className={"tc" + (ext.muted ? " on" : "")} aria-label="Mute external audio" aria-pressed={ext.muted} onClick={() => saveExternal({ muted: !ext.muted })}><span className="ms xs">{ext.muted ? "volume_off" : "volume_up"}</span> {ext.muted ? "Unmute" : "Mute"}</button>
  <span className="ext-times">starts {fmtClock(ext.start)} · uses {fmtClock(ext.source_start)} to {fmtClock(ext.source_end)} of the file</span>
  <button type="button" className="tc" aria-label="Remove external audio" onClick={async () => { try { await api.removeExternalAudio(jobId); await props.onReload(); } catch (err) { props.onToast((err as Error).message); } }}>Remove</button>
  <audio ref={extAudioRef} src={mediaUrl2("/api/projects/" + encodeURIComponent(jobId) + "/media/external-audio") + "?v=" + encodeURIComponent(ext.file)} preload="auto" />
</div> : null}
<div className="tl-scroll" style={{ order: 100 }}>
  <TL.ViewportScrollbar className="tl-scrollbar" aria-label="Timeline scroll and zoom">
    <TL.ViewportScrollbarThumb>
      <TL.ViewportScrollbarHandle side="start" />
      <TL.ViewportScrollbarHandle side="end" />
    </TL.ViewportScrollbarThumb>
  </TL.ViewportScrollbar>
</div>
        <div className="playhead" data-time={props.time.toFixed(2)} style={{ left: `calc(104px + (100% - 104px) * ${((props.time - windowStart) / span).toFixed(5)})` }} />
      </div>
    </footer>
    </TL.KeyboardScope>
    </TimelineProvider>
  );
}

// Track options live in a menu that is always visible, so lock, hide, mute,
// collapse and reorder can be reached without hovering a narrow track name.
// A mouse press on a track menu item acts at once, because the menu closes on
// press and the click then lands on the timeline underneath. Close the menu
// afterwards so the next press on the track button opens it again.
function closeTrackMenu(el: HTMLElement) {
  window.setTimeout(() => el.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })), 0);
}

function TrackMenu(props: { id: string; label: string; view: TrackView; onSet: (patch: TrackView) => void; onMove: (dir: number) => void }) {
  const v = props.view;
  const active = !!(v.locked || v.hidden || v.muted || v.collapsed);
  const item = (name: string, icon: string, on: boolean | undefined, fn: () => void) => (
    <Menu.Item className={"menu-item track-menu-item" + (on ? " on" : "")} aria-label={props.label + " " + name} onClick={(e) => { if (e.detail === 0) fn(); }} onPointerDown={(e) => { if (e.button === 0) { fn(); closeTrackMenu(e.currentTarget); } }}>
      <span className="ms xs">{icon}</span> {name.charAt(0).toUpperCase() + name.slice(1)}{on ? " ✓" : ""}
    </Menu.Item>
  );
  return (
    <Menu.Root>
      <Menu.Trigger className={"tc track-menu-btn" + (active ? " on" : "")} aria-label={props.label + " track options"} title={props.label + " track options"} onPointerDown={(e) => e.stopPropagation()}>
        <span className="ms xs">{v.locked ? "lock" : v.muted ? "volume_off" : "more_vert"}</span>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={4} align="start" className="menu-positioner">
          <Menu.Popup className="menu track-menu">
            {item("lock", v.locked ? "lock" : "lock_open", v.locked, () => props.onSet({ locked: !v.locked }))}
            {item("hide", v.hidden ? "visibility_off" : "visibility", v.hidden, () => props.onSet({ hidden: !v.hidden }))}
            {item("mute", v.muted ? "volume_off" : "volume_up", v.muted, () => props.onSet({ muted: !v.muted }))}
            {item("collapse", v.collapsed ? "unfold_more" : "unfold_less", v.collapsed, () => props.onSet({ collapsed: !v.collapsed }))}
            <Menu.Item className="menu-item track-menu-item" aria-label={props.label + " move up"} onClick={(e) => { if (e.detail === 0) props.onMove(-1); }} onPointerDown={(e) => { if (e.button === 0) { props.onMove(-1); closeTrackMenu(e.currentTarget); } }}><span className="ms xs">arrow_upward</span> Move up</Menu.Item>
            <Menu.Item className="menu-item track-menu-item" aria-label={props.label + " move down"} onClick={(e) => { if (e.detail === 0) props.onMove(1); }} onPointerDown={(e) => { if (e.button === 0) { props.onMove(1); closeTrackMenu(e.currentTarget); } }}><span className="ms xs">arrow_downward</span> Move down</Menu.Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

export type TrackView = { locked?: boolean; hidden?: boolean; collapsed?: boolean; muted?: boolean; height?: number; name?: string };
export type ExternalAudio = { file: string; name: string; duration: number; start: number; source_start: number; source_end: number; volume: number; muted: boolean };
export type TimelineExtras = {
  markers?: { id: string; time: number; label?: string }[];
  in_point?: number | null;
  out_point?: number | null;
  loop?: boolean;
  snap?: boolean;
  playback_rate?: number;
  tracks?: Record<string, TrackView>;
  track_order?: string[];
  external_audio?: ExternalAudio | null;
};
