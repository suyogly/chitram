import { Dialog } from "@base-ui/react/dialog";
import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import type { EditorPayload } from "../../api/types";
import { fmtTotal } from "../../lib/format";
import { Button } from "../ui";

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
    <Dialog.Root open onOpenChange={(open) => { if (!open) props.onClose(); }}>
      <Dialog.Portal>
        <Dialog.Backdrop className="overlay" />
        <Dialog.Popup className="dialog">
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <div><Dialog.Title render={<h1 />}>Export video</Dialog.Title><Dialog.Description className="sub">{props.payload.project.name}.mp4 · {fmtTotal(props.payload.project.duration)}</Dialog.Description></div>
            <Dialog.Close className="icon-sq close" aria-label="Close"><span className="ms sm">close</span></Dialog.Close>
          </div>
          <div>
            <div className="kv"><span>Format</span><strong>MP4 (H.264)</strong></div>
            <div className="kv"><span>Resolution</span><strong>{res}</strong></div>
            <div className="kv"><span>Script</span><strong>{script}</strong></div>
          </div>
          <div>
            <h3 style={{ margin: "0 0 8px", fontSize: 14 }}>Captions</h3>
            <RadioGroup className="export-opts" aria-label="Captions" value={props.mode} onValueChange={(v) => props.onMode(v as "burned" | "srt")}>
              <Radio.Root value="burned" className="export-opt"><strong>Burned into video</strong><small>Ready for Reels</small></Radio.Root>
              <Radio.Root value="srt" className="export-opt"><strong>Separate SRT</strong><small>Subtitle file</small></Radio.Root>
            </RadioGroup>
          </div>
          <div className="dialog-actions">
            <Dialog.Close className="ghost">Cancel</Dialog.Close>
            <Button className="primary" onClick={props.onExport}>{props.mode === "srt" ? "Export SRT" : "Export MP4"}</Button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
