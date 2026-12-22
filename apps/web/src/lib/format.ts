export function fmtClock(t: number): string {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60);
  const s = Math.floor(t % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function fmtDur(t: number): string {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60);
  const s = Math.round(t % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function fmtTime(t: number): string {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60);
  const s = t % 60;
  return `${m}:${s.toFixed(1).padStart(4, "0")}`;
}

export function stripStops(text: string): string {
  return (text || "").replace(/[.।]/g, "");
}
