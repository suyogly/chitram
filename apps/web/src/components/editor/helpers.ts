import type { EditorPayload } from "../../api/types";

export function toggle(video: HTMLVideoElement | null) {
  if (!video) return;
  if (video.paused) video.play();
  else video.pause();
}

export function mapCuts(payload: EditorPayload) {
  return payload.cuts.cuts.filter((c) => c.active !== false).map((c) => {
    let t = 0;
    for (const r of payload.cuts.keep_ranges || []) {
      if (c.source_start >= r.source_end - 0.02) t = r.new_end;
      else if (c.source_start >= r.source_start) { t = r.new_start + (c.source_start - r.source_start); break; }
    }
    return { ...c, t };
  });
}

export function drawWave(canvas: HTMLCanvasElement | null, peaks: number[]) {
  if (!canvas) return;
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
  for (let i = 0; i < n; i++) {
    const ph = Math.max(2, peaks[i] * (h - 6));
    ctx.fillRect((i / n) * w, (h - ph) / 2, Math.max(1, w / n - 0.5), ph);
  }
}
