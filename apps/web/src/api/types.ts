// API types come from the FastAPI OpenAPI document (generated into ./schema.d.ts).
// Only UI-only types are declared here. Regenerate with: npm run gen:api
import type * as Api from "./schema";

export type {
  Caption,
  CaptionStyle,
  Clip,
  CutsInfo,
  EditorPayload,
  EditorState,
  ExportResult,
  FaceInfo,
  FormatState,
  JobStatus,
  PacingState,
  ProjectCard,
  ProjectList,
  QueueInfo,
} from "./schema";

export type CutItem = Api.CutItem;
export type EditorPatch = Api.EditorPatch;

export type ScriptVersion = "romanized" | "devanagari";
export type Aspect = "9:16" | "4:5" | "16:9";
export type InspectorTab = "style" | "cuts" | "format";
export type ExportMode = NonNullable<Api.ExportRequest["captions"]>;

export interface ApiError {
  error: { code: string; message: string; request_id?: string | null };
}
