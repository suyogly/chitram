import type { Caption, CutItem, InspectorTab } from "../../api/types";
import { fmtTime } from "../../lib/format";

export function CaptionPanel(props: {
  tab: InspectorTab;
  captions: Caption[];
  cuts: Array<CutItem & { t: number }>;
  selectedCaption: string | null;
  selectedCut: number | null;
  search: string;
  searchOpen: boolean;
  onSearchOpen: () => void;
  onSearch: (v: string) => void;
  onSelect: (id: string) => void;
  onPlay: (cap: Caption) => void;
  onEdit: (id: string, text: string) => void;
  onToggle: (id: string) => void;
  onAdd: () => void;
  onCut: (id: number) => void;
}) {
  const caps = props.captions.filter((c) => !props.search || c.text.toLowerCase().includes(props.search.toLowerCase()));
  return (
    <section className="panel">
      <div className="panel-h">
        <div><h2 style={{ display: "inline" }}>Captions</h2><span className="count">{props.tab === "cuts" ? `${props.cuts.length} cuts` : props.captions.length}</span></div>
        <div style={{ display: "flex", gap: 4 }}>
          <button className="icon-sq" type="button" onClick={props.onSearchOpen}><span className="ms sm">search</span></button>
          <button className="icon-sq" type="button" onClick={props.onAdd}><span className="ms sm">add</span></button>
        </div>
      </div>
      {props.searchOpen ? <input className="search" style={{ width: "auto", margin: "0 8px 8px" }} placeholder="Search captions" value={props.search} onChange={(e) => props.onSearch(e.target.value)} /> : null}
      <div className="cap-list">
        {props.tab === "cuts" ? props.cuts.map((c) => (
          c.kind === "pause"
            ? <button key={`cut-${c.id}`} className="pause-row" type="button" onClick={() => props.onCut(c.id)}><span>Pause shortened</span><span>{(c.kept_air || 0.5).toFixed(1)} s</span></button>
            : <button key={`cut-${c.id}`} className="cut-row" type="button" onClick={() => props.onCut(c.id)}><span className="ms sm">content_cut</span><div className="txt"><b>{c.label}</b><div className="meta">{fmtTime(c.t)} · -{Number(c.duration || 0).toFixed(1)} s</div></div></button>
        )) : null}
        {caps.map((c) => {
          const on = c.id === props.selectedCaption;
          return (
            <button key={c.id} className={`cap ${on ? "on" : ""}`} type="button" onClick={() => props.onSelect(c.id)}>
              <span className="ms" onClick={(e) => { e.stopPropagation(); props.onPlay(c); }}>play_circle</span>
              <div className="txt">
                {on ? <input className="edit" defaultValue={c.text} onClick={(e) => e.stopPropagation()} onBlur={(e) => props.onEdit(c.id, e.target.value)} /> : <b>{c.text}</b>}
                <div className="meta">{fmtTime(c.start)} · {Math.max(0, c.end - c.start).toFixed(1)}s</div>
              </div>
              {on ? <span className="ms sm" onClick={(e) => { e.stopPropagation(); props.onToggle(c.id); }}>{c.visible === false ? "visibility_off" : "visibility"}</span> : null}
            </button>
          );
        })}
      </div>
    </section>
  );
}
