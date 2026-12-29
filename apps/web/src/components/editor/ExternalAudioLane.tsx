import { useEffect, useMemo, useRef, useState } from "react";
import { TimelineEngine } from "@techsquidtv/canvas-timeline/core";
import { Timeline as TL, TimelineProvider } from "@techsquidtv/canvas-timeline/react";
import { CanvasRenderer } from "@techsquidtv/canvas-timeline/renderer";
import type { TimelineRendererThemeInput } from "@techsquidtv/canvas-timeline/renderer";
import { fromSeconds, toSeconds } from "@techsquidtv/canvas-timeline/utils";
import type { ExternalAudio } from "./Timeline";

const TRACK = "external";
const THEME: TimelineRendererThemeInput = {
  colors: {
    background: "#f2ede3",
    clip: { bg: "#e7efe2", bgSelected: "#d8e8cf", border: "#b9cdb0", borderSelected: "#6f9a5f", text: "#1c1a17", textSelected: "#1c1a17" },
    track: { divider: "rgba(0,0,0,0)" },
  },
  fonts: { clip: "500 12px Inter, sans-serif" },
  metrics: { rulerHeight: 0, trackHeight: 36, clipRadius: 10, clipInsetY: 3, clipLabelPaddingX: 8, trackDividerWidth: 0, borderWidth: 0 },
};

// External audio clip on its own canvas-timeline engine, kept in step with the
// main timeline's zoom and scroll. The library's clip interaction layer moves
// and trims the clip; the result is saved to the editor state.
export function ExternalAudioLane(props: {
  audio: ExternalAudio;
  duration: number;
  width: number;
  zoomScale: number;
  scrollLeft: number;
  snap: boolean;
  locked: boolean;
  height: number;
  selected: boolean;
  onSelect: () => void;
  onChange: (patch: Partial<ExternalAudio>) => void;
}) {
  const engine = useMemo(() => new TimelineEngine({ tracks: [], duration: fromSeconds(props.duration), zoomScale: 1, snapEnabled: true }), []);
  const editing = useRef(false);
  const [, setTick] = useState(0);
  const audioRef = useRef(props.audio);
  audioRef.current = props.audio;
  const onChangeRef = useRef(props.onChange);
  onChangeRef.current = props.onChange;

  useEffect(() => {
    engine.setDuration(fromSeconds(props.duration));
    engine.setViewportWidth(props.width);
    if (Math.abs(engine.zoomScale - props.zoomScale) > 1e-6) engine.setZoomScale(props.zoomScale);
    if (Math.abs(engine.scrollLeft - props.scrollLeft) > 0.01) engine.setScrollLeft(props.scrollLeft);
    engine.setSnappingEnabled(props.snap);
  }, [engine, props.duration, props.width, props.zoomScale, props.scrollLeft, props.snap]);

  const a = props.audio;
  useEffect(() => {
    if (editing.current) return;
    if (engine.tracks.some((t: { id: string }) => t.id === TRACK)) engine.removeTrack(TRACK);
    const len = Math.max(0.05, a.source_end - a.source_start);
    engine.addTrack({
      id: TRACK, kind: "audio", selected: false, locked: props.locked, muted: false, visible: true, height: props.height,
      clips: [{
        id: "external-audio", sourceId: "external-audio",
        timelineStart: fromSeconds(a.start), timelineEnd: fromSeconds(a.start + len),
        sourceStart: fromSeconds(a.source_start), selected: props.selected,
        movable: !props.locked, resizable: !props.locked,
        label: a.name,
      }],
    });
    setTick((n) => n + 1);
  }, [engine, a.start, a.source_start, a.source_end, a.name, props.locked, props.height, props.selected, props.zoomScale]);

  useEffect(() => {
    const reject = (message: string) => ({ valid: false, reason: "policy-rejected" as const, message });
    engine.setEditPolicy({
      canPlaceClip: (ctx) => {
        const cmd = ctx.command as { type: string; startTime?: Parameters<typeof toSeconds>[0] };
        if (cmd.type !== "move" || !cmd.startTime) return undefined;
        return toSeconds(cmd.startTime) < -0.001 ? reject("audio cannot start before 0") : undefined;
      },
      canTrimClip: (ctx) => {
        const cmd = ctx.command as { type: string; edge: "start" | "end"; newTime: Parameters<typeof toSeconds>[0] };
        if (cmd.type !== "trim" || !ctx.clip) return undefined;
        const e = audioRef.current;
        const t = toSeconds(cmd.newTime);
        const s0 = toSeconds(ctx.clip.timelineStart), e0 = toSeconds(ctx.clip.timelineEnd);
        // trimming may not reveal audio beyond the file's own start or end
        if (cmd.edge === "start" && (t < s0 - e.source_start - 0.001 || t < -0.001 || t > e0 - 0.05)) return reject("audio start out of range");
        if (cmd.edge === "end" && (t > e0 + (e.duration - e.source_end) + 0.001 || t < s0 + 0.05)) return reject("audio end out of range");
        return undefined;
      },
    });
  }, [engine]);

  useEffect(() => {
    const offP = engine.on("edit:preview", () => { editing.current = true; });
    const offC = engine.on("edit:commit", () => {
      editing.current = false;
      const track = engine.tracks.find((t: { id: string }) => t.id === TRACK);
      const clip = track?.clips?.[0] as { timelineStart: Parameters<typeof toSeconds>[0]; timelineEnd: Parameters<typeof toSeconds>[0]; sourceStart: Parameters<typeof toSeconds>[0] } | undefined;
      if (!clip) return;
      const e = audioRef.current;
      const start = Math.max(0, toSeconds(clip.timelineStart));
      const len = toSeconds(clip.timelineEnd) - toSeconds(clip.timelineStart);
      const ss = Math.max(0, toSeconds(clip.sourceStart));
      const r = (n: number) => Math.round(n * 1000) / 1000;
      if (Math.abs(start - e.start) > 0.002 || Math.abs(ss - e.source_start) > 0.002 || Math.abs(ss + len - e.source_end) > 0.002) {
        onChangeRef.current({ start: r(start), source_start: r(ss), source_end: r(Math.min(e.duration, ss + len)) });
      } else setTick((n) => n + 1);
    });
    const offS = engine.on("clip:select", () => { if (engine.getSelectedClipIds().length) props.onSelect(); });
    return () => { offP?.(); offC?.(); offS?.(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [engine]);

  return (
    <TimelineProvider engine={engine}>
      <div className="ext-audio-canvas" style={{ height: props.height }} data-ext-start={a.start.toFixed(3)} data-ext-source-start={a.source_start.toFixed(3)} data-ext-source-end={a.source_end.toFixed(3)}>
        <CanvasRenderer showRulerLabels={false} showInOutPoints={false} showSnapLines theme={THEME} onRenderError={(err) => console.warn("external audio lane:", err.reason, err.message)} />
        <TL.ClipInteractionLayer rulerHeight={0} trackHeight={props.height} keyboardNavigation={false} aria-label="External audio clip" />
      </div>
    </TimelineProvider>
  );
}
