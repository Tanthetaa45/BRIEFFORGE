export type SessionStatus = "analyzing" | "needs_input" | "in_review" | "final";

export type ElementKind = "text" | "barcode" | "image" | "dieline";

export interface BBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface TextLine {
  text: string;
  bbox: BBox;
}

export interface ArtworkElement {
  id: string;
  page: number;
  panel: string;
  kind: ElementKind;
  text: string;
  search_text: string;
  bbox: BBox;
  lines: TextLine[];
  font_size: number;
  source: "pdf" | "ocr" | "geometry";
  confidence: number;
}

export interface PageSize {
  width: number;
  height: number;
}

export interface Sentence {
  id: string;
  text: string;
  start: number;
  end: number;
}

export interface EmailChange {
  id: string;
  theme: "weight" | "recipe" | "copy" | "barcode" | "other";
  action: "replace" | "remove" | "add" | "leave_empty";
  target_description: string;
  old_value?: string | null;
  new_value?: string | null;
  source_sentence_ids: string[];
  source_quote: string;
  certainty: number;
}

export interface Locator {
  change_id: string;
  element_ids: string[];
  matched_text: Record<string, string>;
  match_method: "exact" | "fuzzy" | "semantic" | "adjudicated" | "geometry" | "none";
  confidence: number;
  not_found: boolean;
  multiple_occurrences: boolean;
}

export interface ImpliedChange {
  id: string;
  rule_id: string;
  trigger_change_id?: string | null;
  element: string;
  element_ids: string[];
  current_value: string;
  new_value: string;
  reason: string;
  origin: "implied" | "ai_suggested";
  confidence: number;
  informational: boolean;
  needs_question?: string | null;
}

export interface Conflict {
  id: string;
  change_id?: string | null;
  kind:
    | "value_mismatch"
    | "not_found"
    | "ambiguous"
    | "sheet_vs_artwork"
    | "instruction_overlap"
    | "text_fidelity"
    | "claim_conflict";
  description: string;
  evidence: Record<string, string>;
  element_ids: string[];
  options: string[];
  default_option: string;
  blocking: boolean;
}

export interface Question {
  id: string;
  prompt: string;
  why_we_ask: string;
  rule_id?: string | null;
  answer_type: "choice" | "text";
  options: string[];
  default: string;
  blocks_rows: string[];
}

export type RowStatus = "pending" | "accepted" | "edited" | "rejected" | "deferred";
export type RowOrigin = "requested" | "implied" | "ai_suggested" | "from_answer" | "manual";

export interface BriefRow {
  id: string;
  origin: RowOrigin;
  theme: string;
  element: string;
  current_value: string;
  new_value: string;
  location: string;
  element_ids: string[];
  reason: string;
  source: string;
  rule_id?: string | null;
  match_method: string;
  confidence: number;
  status: RowStatus;
  flags: string[];
}

export interface DoNotChange {
  group: string;
  element_ids: string[];
  items: string[];
  note: string;
}

export interface SessionState {
  session_id: string;
  status: SessionStatus;
  final_version: number;
  email_text?: string;
  pdf_hash?: string;
  is_sample?: boolean;
  page_sizes?: PageSize[];
  warnings?: string[];
  sentences?: Sentence[];
  elements?: ArtworkElement[];
  changes?: EmailChange[];
  locators?: Locator[];
  implied?: ImpliedChange[];
  conflicts?: Conflict[];
  questions?: Question[];
  answers?: Record<string, string>;
  rows?: BriefRow[];
  do_not_change?: DoNotChange[];
  fallbacks?: string[];
}

export interface HealthResponse {
  status: string;
}

export interface SessionCreateResponse {
  session_id: string;
}

export interface CreateSessionInput {
  artwork: File;
  email: string;
  sheet?: File | null;
}

export type WorkflowStepId = "upload" | "analyze" | "review" | "export";
