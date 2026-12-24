import type { EditorPayload } from "../../api/types";
import { fmtTotal } from "../../lib/format";

export type ExportMode = "burned" | "srt";

export function ExportDialog(props: {
  payload: EditorPayload;
  mode: "burned" | "srt";
  onMode: (mode: "burned" | "srt") => void;
  onClose: () => void;
  onExport: () => void;
}) {
  const aspect = props.payload.state.format.aspect || "9:16";
  const res = aspect === "16:9" ? "1920 × 1080" : aspect === "4:5" ? "1080 × 1350" : "1080 × 1920";
  const script = props.payload.state.script === "devanagari" ? "Devanagari + English" : "Romanized Nepali";
  return (
    <div className="overlay">
      <div className="dialog">
        <div style={{ display: "flex", justifyContent: "space-between" }}>
          <div><h1>Export video</h1><div className="sub">{props.payload.project.name}.mp4 · {fmtTotal(props.payload.project.duration)}</div></div>
          <button className="icon-sq close" type="button" onClick={props.onClose}><span className="ms sm">close</span></button>
        </div>
        <div>
          <div className="kv"><span>Format</span><strong>MP4 (H.264)</strong></div>
          <div className="kv"><span>Resolution</span><strong>{res}</strong></div>
          <div className="kv"><span>Script</span><strong>{script}</strong></div>
        </div>
        <div>
          <h3 style={{ margin: "0 0 8px", fontSize: 14 }}>Captions</h3>
          <div className="export-opts">
            <button type="button" className={props.mode === "burned" ? "on" : ""} onClick={() => props.onMode("burned")}><strong>Burned into video</strong><small>Ready for Reels</small></button>
            <button type="button" className={props.mode === "srt" ? "on" : ""} onClick={() => props.onMode("srt")}><strong>Separate SRT</strong><small>Subtitle file</small></button>
          </div>
        </div>
        <div className="dialog-actions">
          <button className="ghost" type="button" onClick={props.onClose}>Cancel</button>
          <button className="primary" type="button" onClick={props.onExport}>{props.mode === "srt" ? "Export SRT" : "Export MP4"}</button>
        </div>
      </div>
    </div>
  );
}
