import type { Caption, CutItem, InspectorTab } from "../../api/types";
import { fmtTime } from "../../lib/format";
import { Button, Input, Scroll, Tip } from "../ui";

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
          <Tip label="Search captions">
            <Button className="icon-sq" aria-label="Search captions" aria-pressed={props.searchOpen} onClick={props.onSearchOpen}><span className="ms sm">search</span></Button>
          </Tip>
          <Tip label="Add caption at the playhead">
            <Button className="icon-sq" aria-label="Add caption" onClick={props.onAdd}><span className="ms sm">add</span></Button>
          </Tip>
        </div>
      </div>
      {props.searchOpen ? <Input className="search" style={{ width: "auto", margin: "0 8px 8px" }} placeholder="Search captions" aria-label="Search captions" value={props.search} onChange={(e) => props.onSearch(e.target.value)} /> : null}
      <Scroll className="cap-list">
        {props.tab === "cuts" ? props.cuts.map((c) => (
          c.kind === "pause"
            ? <Button key={`cut-${c.id}`} className="pause-row" onClick={() => props.onCut(c.id)}><span>Pause shortened</span><span>{(c.kept_air || 0.5).toFixed(1)} s</span></Button>
            : <Button key={`cut-${c.id}`} className="cut-row" onClick={() => props.onCut(c.id)}><span className="ms sm">content_cut</span><div className="txt"><b>{c.label}</b><div className="meta">{fmtTime(c.t)} · -{Number(c.duration || 0).toFixed(1)} s</div></div></Button>
        )) : null}
        {caps.map((c) => {
          const on = c.id === props.selectedCaption;
          return (
            <Button key={c.id} className={`cap ${on ? "on" : ""}`} aria-pressed={on} onClick={() => props.onSelect(c.id)}>
              <Tip label="Play from this caption">
                <span className="ms" role="button" aria-label="Play from this caption" onClick={(e) => { e.stopPropagation(); props.onPlay(c); }}>play_circle</span>
              </Tip>
              <div className="txt">
                {on ? <Input className="edit" aria-label="Caption text" defaultValue={c.text} onClick={(e) => e.stopPropagation()} onBlur={(e) => props.onEdit(c.id, e.target.value)} /> : <b>{c.text}</b>}
                <div className="meta">{fmtTime(c.start)} · {Math.max(0, c.end - c.start).toFixed(1)}s</div>
              </div>
              {on ? <span className="ms sm" role="button" aria-label={c.visible === false ? "Show caption" : "Hide caption"} onClick={(e) => { e.stopPropagation(); props.onToggle(c.id); }}>{c.visible === false ? "visibility_off" : "visibility"}</span> : null}
            </Button>
          );
        })}
      </Scroll>
    </section>
  );
}
