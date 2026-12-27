import { Tabs } from "@base-ui/react/tabs";
import { NumberField } from "@base-ui/react/number-field";
import type { CaptionStyle, EditorPayload, InspectorTab } from "../../api/types";
import { fmtTime } from "../../lib/format";
import { Button, Choice, FontSelect, Range, Scroll, Switch } from "../ui";

const POSITIONS = ["top-left", "top-center", "top-right", "middle-left", "middle-center", "middle-right", "bottom-left", "bottom-center", "bottom-right"];

export function Inspector(props: {
  tab: InspectorTab;
  style: CaptionStyle;
  payload: EditorPayload;
  selectedCut: number | null;
  onTab: (tab: InspectorTab) => void;
  onStyle: (patch: Partial<CaptionStyle>) => void;
  styleNow?: () => Record<string, unknown>;
  onStylePatch?: (patch: Record<string, unknown>) => void;
  onFormat: (patch: Record<string, unknown>) => void;
  onRestore: () => void;
  onKeep: () => void;
  onPacing: (patch: Record<string, unknown>) => void;
}) {
  const s = props.style;
  const f = props.payload.state.format;
  const pacing = props.payload.state.pacing;
  const sel = props.payload.cuts.cuts.find((c) => c.id === props.selectedCut) || props.payload.cuts.cuts[0];
  const sx = s as CaptionStyle & { caption_width?: number };
  const widthPct = Math.round(Number(sx.caption_width || 0));
  const cx = s.caption_x ?? 0.5;
  const cy = s.caption_y ?? 0.75;
  const size = Math.round(s.size_px);
  return (
    <aside className="panel inspector">
      <Tabs.Root value={props.tab} onValueChange={(v) => props.onTab(v as InspectorTab)}>
        <Tabs.List className="tabs" aria-label="Inspector">
          {(["style", "cuts", "format"] as InspectorTab[]).map((tab) => (
            <Tabs.Tab key={tab} value={tab}>{tab[0].toUpperCase() + tab.slice(1)}</Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs.Root>
      <Scroll className="insp-body">
        {props.tab === "style" ? (
          <>
            <Choice
              className="seg"
              ariaLabel="Caption scope"
              value={s.scope === "this" ? "this" : "all"}
              onChange={(v) => props.onStyle({ scope: v })}
              options={[{ value: "all", label: "All captions" }, { value: "this", label: "This caption" }]}
            />
            <div>
              <h3>Presets</h3>
              <Choice
                className="presets"
                ariaLabel="Caption preset"
                value={s.preset}
                onChange={(v) => props.onStyle({ preset: v })}
                options={[
                  { value: "karaoke", label: <><span className="sample" style={{ fontFamily: "Cormorant Garamond, serif", fontStyle: "italic" }}>want</span><span className="lbl">Karaoke</span></> },
                  { value: "word", label: <><span className="sample">word</span><span className="lbl">Active</span></> },
                  { value: "plain", label: <><span className="sample">clean</span><span className="lbl">Plain</span></> },
                ].map((o) => ({ ...o, className: "preset" }))}
              />
            </div>
            <div>
              <h3>Type & Color</h3>
              <div className="type-row"><div className="grow"><small>Supporting caption</small>
                <FontSelect label="Supporting caption font" value={s.supporting_font} options={["Inter", "Noto Sans Devanagari"]} onChange={(v) => props.onStyle({ supporting_font: v })} />
              </div><input className="swatch" type="color" aria-label="Supporting caption colour" value={s.supporting_color} onChange={(e) => props.onStyle({ supporting_color: e.target.value })} /></div>
              <div className="type-row"><div className="grow"><small>Spoken word</small>
                <FontSelect label="Spoken word font" value={s.spoken_font} options={["Cormorant Garamond Italic", "Inter"]} onChange={(v) => props.onStyle({ spoken_font: v })} />
              </div><input className="swatch" type="color" aria-label="Spoken word colour" value={s.spoken_color} onChange={(e) => props.onStyle({ spoken_color: e.target.value })} /></div>
              <div className="stepper"><span className="muted">Size</span>
                <NumberField.Root className="ctrl" min={12} max={64} step={1} value={size} onValueChange={(v) => { if (v != null && Math.round(v) !== size) props.onStyle({ size_px: Math.min(64, Math.max(12, Math.round(v))) }); }}>
                  <NumberField.Decrement className="icon-sq" aria-label="Smaller caption">−</NumberField.Decrement>
                  <NumberField.Group className="size-value"><NumberField.Input className="size-input" aria-label="Caption size in pixels" /><span>px</span></NumberField.Group>
                  <NumberField.Increment className="icon-sq" aria-label="Larger caption">+</NumberField.Increment>
                </NumberField.Root>
              </div>
              <Range label="Caption size" min={12} max={64} step={1} value={size} onChange={(v) => props.onStyle({ size_px: v })} />
              <div className="space-row"><span className="muted">Spacing</span><span>{Number(s.spacing_em).toFixed(2)} em</span></div>
              <Range label="Caption spacing" min={-0.08} max={0.04} step={0.01} value={s.spacing_em} onChange={(v) => props.onStyle({ spacing_em: v })} />
            </div>
            <div>
              <h3>Transitions</h3>
              <Choice className="seg" ariaLabel="Transition phase" value={s.transition_phase} onChange={(v) => props.onStyle({ transition_phase: v })}
                options={["in", "hold", "out"].map((p) => ({ value: p, label: p[0].toUpperCase() + p.slice(1) }))} />
              <div style={{ marginTop: 8 }}>
                <Choice className="seg" ariaLabel="Transition unit" value={s.transition_unit} onChange={(v) => props.onStyle({ transition_unit: v })}
                  options={["line", "word", "letter"].map((u) => ({ value: u, label: u[0].toUpperCase() + u.slice(1) }))} />
              </div>
            </div>
            <div>
              <h3>Layout</h3>
              <div className="layout-row"><span className="muted">Words per caption</span><Button className="ghost" style={{ height: 28 }} onClick={() => {
                const order = ["3-4", "3", "4", "2", "5"];
                props.onStyle({ words_per_caption: order[(order.indexOf(s.words_per_caption) + 1) % order.length] });
              }}>{s.words_per_caption}</Button></div>
              <div className="layout-row"><span className="muted">Width</span><span>{widthPct > 0 ? widthPct + "%" : "Auto"}</span></div>
              <Range label="Caption width" min={0} max={96} step={1} value={widthPct} onChange={(v) => {
                props.onStyle({ caption_width: v > 0 && v < 20 ? 20 : v } as Partial<CaptionStyle>);
              }} />
              <div className="layout-row"><span className="muted">Horizontal</span><span>{Math.round(cx * 100)}%</span></div>
              <Range label="Caption horizontal position" min={2} max={98} step={1} value={Math.round(cx * 100)} onChange={(v) => props.onStyle({ caption_x: v / 100 })} />
              <div className="layout-row"><span className="muted">Vertical</span><span>{Math.round(cy * 100)}%</span></div>
              <Range label="Caption vertical position" min={2} max={98} step={1} value={Math.round(cy * 100)} onChange={(v) => props.onStyle({ caption_y: v / 100 })} />
              <div className="layout-row"><span className="muted">Position</span>
                <Choice
                  className="align"
                  ariaLabel="Caption position"
                  value={s.position}
                  onChange={(p) => props.onStyle({ position: p, caption_x: p.endsWith("left") ? 0.25 : p.endsWith("right") ? 0.75 : 0.5, caption_y: p.startsWith("top") ? 0.18 : p.startsWith("middle") ? 0.5 : 0.75 })}
                  options={POSITIONS.map((p) => ({ value: p, label: null, ariaLabel: p.replace("-", " ") }))}
                />
              </div>
            </div>
          </>
        ) : null}
        {props.tab === "cuts" ? (
          <>
            <div><h3>Selected cut</h3>
              {sel ? <div className="cut-card"><div className="row"><strong>{sel.label}</strong><span>{fmtTime(0)} – {fmtTime(sel.duration || 0)}</span></div>
                <div className="cut-actions"><Button className="restore" onClick={props.onRestore}>Restore clip</Button><Button className="keep" onClick={props.onKeep}>Keep cut</Button></div>
              </div> : <p className="muted">No cuts yet.</p>}
            </div>
            <div><h3>Pacing</h3>
              <div className="fmt-row"><span className="muted">Max pause</span><Button className="ghost" style={{ height: 28 }} onClick={() => props.onPacing({ max_pause: pacing.max_pause >= 1 ? 0.5 : Number((pacing.max_pause + 0.1).toFixed(1)) })}>{Number(pacing.max_pause || 0.5).toFixed(1)} s</Button></div>
              <div className="fmt-row"><span className="muted">Remove retakes</span><Switch label="Remove retakes" checked={pacing.remove_retakes !== false} onChange={(on) => props.onPacing({ remove_retakes: on })} /></div>
              <div className="fmt-row"><span className="muted">Saved time</span><strong>{Number(props.payload.cuts.saved_time || 0).toFixed(1)} s</strong></div>
            </div>
          </>
        ) : null}
        {props.tab === "format" ? (
          <>
            <div><h3>Aspect ratio</h3>
              <Choice className="aspects" ariaLabel="Aspect ratio" value={f.aspect || "9:16"} onChange={(a) => props.onFormat({ aspect: a })}
                options={(["9:16", "4:5", "16:9"] as const).map((a) => ({ value: a, label: a }))} />
            </div>
            <div><h3>Landscape to vertical</h3>
              <div className="fmt-row"><span className="muted">Keep face centered</span><Switch label="Keep face centered" checked={!!f.keep_face_centered} onChange={(on) => props.onFormat({ keep_face_centered: on })} /></div>
              <div className="fmt-row"><span className="muted">Horizontal pan</span><span>{f.pan_x || 0} px</span></div>
              <Range label="Horizontal pan" min={-240} max={240} value={f.pan_x || 0} onChange={(v) => props.onFormat({ pan_x: v })} />
              <div className="fmt-row"><span className="muted">Zoom</span><span>{f.zoom || 100}%</span></div>
              <Range label="Zoom" min={80} max={160} value={f.zoom || 100} onChange={(v) => props.onFormat({ zoom: v })} />
            </div>
          </>
        ) : null}
      </Scroll>
    </aside>
  );
}
