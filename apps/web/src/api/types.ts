export type ScriptVersion = "romanized" | "devanagari";
export type Aspect = "9:16" | "4:5" | "16:9";
export type InspectorTab = "style" | "cuts" | "format";

export interface JobStatus {
  stage: string;
  ready: boolean;
  error: string | null;
  steps: string[];
  processing: boolean;
}

export interface ProjectCard {
  id: string;
  name: string;
  duration: number;
  aspect: Aspect | string;
  script: ScriptVersion | string;
  script_label: string;
  edited: string;
  updated_at?: string;
  ready: boolean;
  status: JobStatus;
  preview_caption: string;
  spoken_word: string;
  has_thumb: boolean;
}

export interface Caption {
  id: string;
  group: number;
  start: number;
  end: number;
  text: string;
  words: string[];
  word_starts: number[];
  visible: boolean;
}

export interface CaptionStyle {
  preset: string;
  scope: "all" | "this";
  supporting_font: string;
  supporting_color: string;
  spoken_font: string;
  spoken_color: string;
  size_px: number;
  spacing_em: number;
  transition_phase: string;
  transition_unit: string;
  words_per_caption: string;
  position: string;
  caption_x: number;
  caption_y: number;
}

export interface FormatState {
  aspect: Aspect | string;
  keep_face_centered: boolean;
  pan_x: number;
  zoom: number;
}

export interface PacingState {
  max_pause: number;
  remove_retakes: boolean;
  pause_threshold: number;
}

export interface Clip {
  id: string;
  start: number;
  end: number;
}

export interface EditorState {
  job_id: string;
  name: string;
  script: ScriptVersion;
  style: CaptionStyle;
  caption_overrides: Record<string, Partial<CaptionStyle>>;
  format: FormatState;
  pacing: PacingState;
  captions: Record<string, Caption[]>;
  clips: Clip[];
  splits: number[];
  hidden_cuts: number[];
  selected_cut: number | null;
  playhead: number;
  history?: unknown[];
  future?: unknown[];
}

export interface CutItem {
  id: number;
  kind: "retake" | "pause" | string;
  label: string;
  source_start: number;
  source_end: number;
  duration: number;
  kept_air: number;
  words: string;
  active: boolean;
}

export interface EditorPayload {
  project: ProjectCard;
  state: EditorState;
  probe: { width: number; height: number; duration: number; source_aspect?: string };
  cuts: {
    cuts: CutItem[];
    saved_time: number;
    source_duration: number;
    kept_duration: number;
    keep_ranges: Array<{ new_start: number; new_end: number; source_start: number; source_end: number }>;
  };
  thumbs: Array<{ t: number; file: string }>;
  waveform: { buckets: number; peaks: number[] };
  face: { x: number; y: number; found: boolean };
  media: { preview: string; thumb: string };
  status: JobStatus;
}

export interface ExportResult {
  kind: "mp4" | "srt";
  filename: string;
  download: string;
  width?: number;
  height?: number;
}

export interface ApiError {
  error: { code: string; message: string };
}
