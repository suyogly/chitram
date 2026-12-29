// Generated from the FastAPI OpenAPI document by scripts/generate_api_types.py.
// Do not edit by hand. Regenerate with: npm run gen:api (in apps/web).

export interface Body_upload_external_audio_api_projects__job_id__external_audio_post {
  file: string;
}

export interface Body_upload_project_api_projects_post {
  file: string;
}

export interface Caption {
  id: string;
  group: number;
  start: number;
  end: number;
  text: string;
  words: string[];
  word_starts: number[];
  visible?: boolean;
  token_indices?: number[] | null;
  [key: string]: unknown;
}

export interface CaptionCreate {
  text?: string;
  start?: number;
  end?: number;
}

export interface CaptionPatch {
  id: string;
  group?: number | null;
  start: number;
  end: number;
  text: string;
  words?: string[] | null;
  word_starts?: number[] | null;
  visible?: boolean | null;
  token_indices?: number[] | null;
  displayed_words?: number | null;
}

export interface CaptionStyle {
  preset: string;
  scope: string;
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
  [key: string]: unknown;
}

export interface CaptionStylePatch {
  preset?: "karaoke" | "word" | "plain" | null;
  scope?: "all" | "this" | null;
  supporting_font?: string | null;
  supporting_color?: string | null;
  spoken_font?: string | null;
  spoken_color?: string | null;
  size_px?: number | null;
  spacing_em?: number | null;
  transition_phase?: "in" | "hold" | "out" | null;
  transition_unit?: "line" | "word" | "letter" | null;
  words_per_caption?: "2" | "3" | "3-4" | "4" | "5" | null;
  position?: "top-left" | "top-center" | "top-right" | "middle-left" | "middle-center" | "middle-right" | "bottom-left" | "bottom-center" | "bottom-right" | "dragged" | null;
  caption_x?: number | null;
  caption_y?: number | null;
  caption_width?: number | null;
}

export interface Clip {
  id: string;
  start: number;
  end: number;
}

export interface ClipPatch {
  id: string;
  start: number;
  end: number;
}

export interface CutItem {
  id: number;
  kind: string;
  label: string;
  source_start: number;
  source_end: number;
  duration: number;
  kept_air: number;
  words: string;
  reasons?: string[];
  word_indices?: number[];
  active: boolean;
  [key: string]: unknown;
}

export interface CutsInfo {
  cuts: CutItem[];
  saved_time: number;
  source_duration: number;
  kept_duration: number;
  keep_ranges: KeepRange[];
  pause_log?: unknown[];
  [key: string]: unknown;
}

export interface EditorDefaults {
  style: CaptionStyle;
  format: FormatState;
  pacing: PacingState;
}

export interface EditorPatch {
  name?: string | null;
  script?: "romanized" | "devanagari" | null;
  style?: CaptionStylePatch | null;
  caption_overrides?: Record<string, CaptionStylePatch> | null;
  format?: FormatPatch | null;
  pacing?: PacingPatch | null;
  captions?: Record<string, CaptionPatch[]> | null;
  clips?: ClipPatch[] | null;
  splits?: number[] | null;
  hidden_cuts?: number[] | null;
  selected_cut?: number | null;
  playhead?: number | null;
  timeline?: Record<string, unknown> | null;
}

export interface EditorPayload {
  project: ProjectCard;
  state: EditorState;
  probe: Probe;
  cuts: CutsInfo;
  thumbs: Thumb[];
  waveform: Waveform;
  face: FaceInfo;
  media: MediaLinks;
  defaults: EditorDefaults;
  status: JobStatus;
}

export interface EditorState {
  job_id: string;
  name: string;
  script: string;
  style: CaptionStyle;
  caption_overrides?: Record<string, Record<string, unknown>>;
  format: FormatState;
  pacing: PacingState;
  captions: Record<string, Caption[]>;
  clips: Clip[];
  splits?: number[];
  hidden_cuts?: number[];
  selected_cut?: number | null;
  playhead?: number;
  updated_at?: string | null;
  history?: unknown[] | null;
  future?: unknown[] | null;
  status?: JobStatus | null;
  restored_cuts?: number[] | null;
  rebuild_error?: string | null;
  [key: string]: unknown;
}

export interface ExportRequest {
  captions?: "burned" | "srt";
  script?: "romanized" | "devanagari" | null;
}

export interface ExportResult {
  kind: "mp4" | "srt";
  filename: string;
  download: string;
  script?: string | null;
  width?: number | null;
  height?: number | null;
  aspect?: string | null;
  groups?: number | null;
  srt?: string | null;
  path?: string | null;
  audio?: Record<string, unknown> | null;
}

export interface FaceInfo {
  x: number;
  y: number;
  found: boolean;
  locked?: boolean | null;
  median_face_cx?: number | null;
  crop_x?: number | null;
  detector?: string | null;
  fallback?: string | null;
  [key: string]: unknown;
}

export interface FormatPatch {
  aspect?: "9:16" | "4:5" | "16:9" | null;
  keep_face_centered?: boolean | null;
  pan_x?: number | null;
  zoom?: number | null;
}

export interface FormatState {
  aspect: string;
  keep_face_centered: boolean;
  pan_x: number;
  zoom: number;
  [key: string]: unknown;
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

export interface Health {
  ok: boolean;
  doctor: Record<string, unknown>;
}

export interface JobStatus {
  stage: string;
  ready: boolean;
  error?: string | null;
  steps: string[];
  processing: boolean;
  queue?: QueueInfo | null;
}

export interface KeepRange {
  new_start: number;
  new_end: number;
  source_start: number;
  source_end: number;
  [key: string]: unknown;
}

export interface MediaLinks {
  preview: string;
  thumb: string;
}

export interface PacingPatch {
  max_pause?: number | null;
  remove_retakes?: boolean | null;
  pause_threshold?: number | null;
}

export interface PacingState {
  max_pause: number;
  remove_retakes: boolean;
  pause_threshold: number;
  [key: string]: unknown;
}

export interface Probe {
  width: number;
  height: number;
  duration: number;
  source_aspect?: string | null;
}

export interface ProcessStarted {
  started: boolean;
  job: string;
  queue_job: string;
  queue_status: string;
}

export interface ProjectCard {
  id: string;
  name: string;
  duration: number;
  aspect: string;
  script: string;
  script_label: string;
  edited: string;
  updated_at?: string | null;
  ready: boolean;
  status: JobStatus;
  preview_caption: string;
  spoken_word: string;
  has_thumb: boolean;
  source_aspect?: string | null;
}

export interface ProjectList {
  tenant: string;
  projects: ProjectCard[];
  count: number;
}

export interface QueueInfo {
  id: string;
  status: string;
  attempts: number;
  position?: number | null;
}

export interface QueueStats {
  counts: Record<string, number>;
  workers: (Record<string, unknown>)[];
}

export interface Ready {
  ok: boolean;
  checks: Record<string, unknown>;
  workers: number;
  queue: Record<string, number>;
}

export interface SeedResult {
  projects: ProjectCard[];
}

export interface SplitRequest {
  t?: number;
}

export interface Thumb {
  t: number;
  file: string;
}

export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
  input?: unknown;
  ctx?: Record<string, unknown>;
}

export interface Waveform {
  buckets: number;
  peaks: number[];
}
