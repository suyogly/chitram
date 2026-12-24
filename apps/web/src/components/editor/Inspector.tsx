import type { CaptionStyle, EditorPayload, InspectorTab } from "../../api/types";
import { fmtTime } from "../../lib/format";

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
  // step from the latest requested size, so fast clicks are not lost while a save is in flight
  function stepSize(delta: number) {
    const cur = Number((props.styleNow ? props.styleNow().size_px : undefined) ?? s.size_px ?? 25);
    props.onStyle({ size_px: Math.min(64, Math.max(12, Math.round(cur) + delta)) });
  }
  return (
    <aside className="panel inspector">
      <div className="tabs">
        {(["style", "cuts", "format"] as InspectorTab[]).map((tab) => (
          <button key={tab} type="button" className={props.tab === tab ? "on" : ""} onClick={() => props.onTab(tab)}>{tab[0].toUpperCase() + tab.slice(1)}</button>
        ))}
      </div>
      <div className="insp-body">
        {props.tab === "style" ? (
          <>
            <div className="seg">
              <button type="button" className={s.scope === "all" ? "on" : ""} onClick={() => props.onStyle({ scope: "all" })}>All captions</button>
              <button type="button" className={s.scope === "this" ? "on" : ""} onClick={() => props.onStyle({ scope: "this" })}>This caption</button>
            </div>
            <div>
              <h3>Presets</h3>
              <div className="presets">
                <button type="button" className={`preset ${s.preset === "karaoke" ? "on" : ""}`} onClick={() => props.onStyle({ preset: "karaoke" })}><span className="sample" style={{ fontFamily: "Cormorant Garamond, serif", fontStyle: "italic" }}>want</span><span className="lbl">Karaoke</span></button>
                <button type="button" className={`preset ${s.preset === "word" ? "on" : ""}`} onClick={() => props.onStyle({ preset: "word" })}><span className="sample">word</span><span className="lbl">Active</span></button>
                <button type="button" className={`preset ${s.preset === "plain" ? "on" : ""}`} onClick={() => props.onStyle({ preset: "plain" })}><span className="sample">clean</span><span className="lbl">Plain</span></button>
              </div>
            </div>
            <div>
              <h3>Type & Color</h3>
              <div className="type-row"><div className="grow"><small>Supporting caption</small>
                <select value={s.supporting_font} onChange={(e) => props.onStyle({ supporting_font: e.target.value })}><option>Inter</option><option>Noto Sans Devanagari</option></select>
              </div><input className="swatch" type="color" value={s.supporting_color} onChange={(e) => props.onStyle({ supporting_color: e.target.value })} /></div>
              <div className="type-row"><div className="grow"><small>Spoken word</small>
                <select value={s.spoken_font} onChange={(e) => props.onStyle({ spoken_font: e.target.value })}><option>Cormorant Garamond Italic</option><option>Inter</option></select>
              </div><input className="swatch" type="color" value={s.spoken_color} onChange={(e) => props.onStyle({ spoken_color: e.target.value })} /></div>
              <div className="stepper"><span className="muted">Size</span><div className="ctrl">
                <button className="icon-sq" type="button" aria-label="Smaller caption" onClick={() => stepSize(-1)}>−</button>
                <span>{Math.round(s.size_px)} px</span>
                <button className="icon-sq" type="button" aria-label="Larger caption" onClick={() => stepSize(1)}>+</button>
              </div></div>
              <input className="range" aria-label="Caption size" type="range" min={12} max={64} step={1} value={Math.round(s.size_px)} onChange={(e) => props.onStyle({ size_px: Number(e.target.value) })} />
              <div className="space-row"><span className="muted">Spacing</span><span>{Number(s.spacing_em).toFixed(2)} em</span></div>
              <input className="range" type="range" min={-0.08} max={0.04} step={0.01} value={s.spacing_em} onChange={(e) => props.onStyle({ spacing_em: Number(e.target.value) })} />
            </div>
            <div>
              <h3>Transitions</h3>
              <div className="seg">{["in", "hold", "out"].map((p) => <button key={p} type="button" className={s.transition_phase === p ? "on" : ""} onClick={() => props.onStyle({ transition_phase: p })}>{p[0].toUpperCase() + p.slice(1)}</button>)}</div>
              <div className="seg" style={{ marginTop: 8 }}>{["line", "word", "letter"].map((u) => <button key={u} type="button" className={s.transition_unit === u ? "on" : ""} onClick={() => props.onStyle({ transition_unit: u })}>{u[0].toUpperCase() + u.slice(1)}</button>)}</div>
            </div>
            <div>
              <h3>Layout</h3>
              <div className="layout-row"><span className="muted">Words per caption</span><button className="ghost" type="button" style={{ height: 28 }} onClick={() => {
                const order = ["3-4", "3", "4", "2", "5"];
                props.onStyle({ words_per_caption: order[(order.indexOf(s.words_per_caption) + 1) % order.length] });
              }}>{s.words_per_caption}</button></div>
              <div className="layout-row"><span className="muted">Width</span><span>{widthPct > 0 ? widthPct + "%" : "Auto"}</span></div>
              <input className="range" aria-label="Caption width" type="range" min={0} max={96} step={1} value={widthPct} onChange={(e) => {
                const v = Number(e.target.value);
                props.onStyle({ caption_width: v > 0 && v < 20 ? 20 : v } as Partial<CaptionStyle>);
              }} />
              <div className="layout-row"><span className="muted">Horizontal</span><span>{Math.round(cx * 100)}%</span></div>
              <input className="range" aria-label="Caption horizontal position" type="range" min={2} max={98} step={1} value={Math.round(cx * 100)} onChange={(e) => props.onStyle({ caption_x: Number(e.target.value) / 100 })} />
              <div className="layout-row"><span className="muted">Vertical</span><span>{Math.round(cy * 100)}%</span></div>
              <input className="range" aria-label="Caption vertical position" type="range" min={2} max={98} step={1} value={Math.round(cy * 100)} onChange={(e) => props.onStyle({ caption_y: Number(e.target.value) / 100 })} />
              <div className="layout-row"><span className="muted">Position</span>
                <div className="align">{["top-left","top-center","top-right","middle-left","middle-center","middle-right","bottom-left","bottom-center","bottom-right"].map((p) => (
                  <button key={p} type="button" className={s.position === p ? "on" : ""} onClick={() => props.onStyle({ position: p, caption_x: p.endsWith("left") ? 0.25 : p.endsWith("right") ? 0.75 : 0.5, caption_y: p.startsWith("top") ? 0.18 : p.startsWith("middle") ? 0.5 : 0.75 })} />
                ))}</div>
              </div>
            </div>
          </>
        ) : null}
        {props.tab === "cuts" ? (
          <>
            <div><h3>Selected cut</h3>
              {sel ? <div className="cut-card"><div className="row"><strong>{sel.label}</strong><span>{fmtTime(0)} – {fmtTime(sel.duration || 0)}</span></div>
                <div className="cut-actions"><button className="restore" type="button" onClick={props.onRestore}>Restore clip</button><button className="keep" type="button" onClick={props.onKeep}>Keep cut</button></div>
              </div> : <p className="muted">No cuts yet.</p>}
            </div>
            <div><h3>Pacing</h3>
              <div className="fmt-row"><span className="muted">Max pause</span><button className="ghost" type="button" style={{ height: 28 }} onClick={() => props.onPacing({ max_pause: pacing.max_pause >= 1 ? 0.5 : Number((pacing.max_pause + 0.1).toFixed(1)) })}>{Number(pacing.max_pause || 0.5).toFixed(1)} s</button></div>
              <div className="fmt-row"><span className="muted">Remove retakes</span><button className="ghost" type="button" style={{ height: 28 }} onClick={() => props.onPacing({ remove_retakes: pacing.remove_retakes === false })}>{pacing.remove_retakes === false ? "Off" : "On"}</button></div>
              <div className="fmt-row"><span className="muted">Saved time</span><strong>{Number(props.payload.cuts.saved_time || 0).toFixed(1)} s</strong></div>
            </div>
          </>
        ) : null}
        {props.tab === "format" ? (
          <>
            <div><h3>Aspect ratio</h3><div className="aspects">{(["9:16", "4:5", "16:9"] as const).map((a) => <button key={a} type="button" className={f.aspect === a ? "on" : ""} onClick={() => props.onFormat({ aspect: a })}>{a}</button>)}</div></div>
            <div><h3>Landscape to vertical</h3>
              <div className="fmt-row"><span className="muted">Keep face centered</span><button className={`toggle ${f.keep_face_centered ? "on" : ""}`} type="button" onClick={() => props.onFormat({ keep_face_centered: !f.keep_face_centered })} /></div>
              <div className="fmt-row"><span className="muted">Horizontal pan</span><span>{f.pan_x || 0} px</span></div>
              <input className="range" type="range" min={-240} max={240} value={f.pan_x || 0} onChange={(e) => props.onFormat({ pan_x: Number(e.target.value) })} />
              <div className="fmt-row"><span className="muted">Zoom</span><span>{f.zoom || 100}%</span></div>
              <input className="range" type="range" min={80} max={160} value={f.zoom || 100} onChange={(e) => props.onFormat({ zoom: Number(e.target.value) })} />
            </div>
          </>
        ) : null}
      </div>
    </aside>
  );
}
