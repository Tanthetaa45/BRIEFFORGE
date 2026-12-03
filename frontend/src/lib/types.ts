/*
 * WHAT THIS FILE IS FOR
 *   TypeScript mirror of the backend data models and API responses (elements, changes, locators, implied
 *   changes, conflicts, questions, brief rows, Do-Not-Change, session state, stream frames).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Source of truth is backend/app/models.py and docs/CONTRACTS.md; imported by lib/* and the components.
 *
 * ON THE FRONTEND
 *   Nothing visible; keeps the UI's data shapes in step with the backend.
 */
// ---------------------------------------------------------------------------
// Artwork extraction types (backend/app/models.py, backend/app/pipeline/extract.py)
// ---------------------------------------------------------------------------

/** Rectangle in PDF points, origin top-left (same as PyMuPDF). UI: px = pt * dpi / 72. */
export interface BBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export type BoundingBox = BBox;

export interface TextLine {
  text: string;
  bbox: BBox;
}

export type ElementKind = "text" | "barcode" | "image" | "dieline" | "graphic";

export type ElementSource = "pdf" | "ocr" | "geometry" | "vision";

export interface ArtworkElement {
  id: string;
  /** 1-based page number. */
  page: number;
  panel: string;
  kind: ElementKind;
  text: string;
  search_text: string;
  bbox: BBox;
  lines: TextLine[];
  font_size: number;
  source: ElementSource;
  confidence: number;
}

/** Page dimensions in PDF points (0-based array matching 1-based page numbers). */
export interface PageSize {
  width: number;
  height: number;
}

export interface ElementsResponse {
  elements: ArtworkElement[];
  page_sizes: PageSize[];
  warnings: string[];
}

// ---------------------------------------------------------------------------
// Analysis & review types (backend/app/models.py, backend/app/graph.py)
// ---------------------------------------------------------------------------

export type SessionStatus = "analyzing" | "needs_input" | "in_review" | "final";

export interface Sentence {
  id: string;
  text: string;
  start: number;
  end: number;
}

export type EmailChangeTheme = "weight" | "recipe" | "copy" | "barcode" | "other";

export type EmailChangeAction = "replace" | "remove" | "add" | "leave_empty";

export interface EmailChange {
  id: string;
  theme: EmailChangeTheme;
  action: EmailChangeAction;
  target_description: string;
  old_value?: string | null;
  new_value?: string | null;
  source_sentence_ids: string[];
  source_quote: string;
  certainty: number;
}

export type MatchMethod =
  | "exact"
  | "fuzzy"
  | "semantic"
  | "adjudicated"
  | "geometry"
  | "none";

export interface Locator {
  change_id: string;
  element_ids: string[];
  matched_text: Record<string, string>;
  match_method: MatchMethod;
  confidence: number;
  not_found: boolean;
  multiple_occurrences: boolean;
}

export type ImpliedChangeOrigin = "implied" | "ai_suggested";

export interface ImpliedChange {
  id: string;
  rule_id: string;
  trigger_change_id?: string | null;
  element: string;
  element_ids: string[];
  current_value: string;
  new_value: string;
  reason: string;
  origin: ImpliedChangeOrigin;
  confidence: number;
  informational: boolean;
  needs_question?: string | null;
}

export type ConflictKind =
  | "value_mismatch"
  | "not_found"
  | "ambiguous"
  | "sheet_vs_artwork"
  | "instruction_overlap"
  | "text_fidelity"
  | "claim_conflict";

export interface Conflict {
  id: string;
  change_id?: string | null;
  kind: ConflictKind;
  description: string;
  evidence: Record<string, string>;
  element_ids: string[];
  options: string[];
  default_option: string;
  blocking: boolean;
}

export type QuestionAnswerType = "choice" | "text";

export interface Question {
  id: string;
  prompt: string;
  why_we_ask: string;
  rule_id?: string | null;
  answer_type: QuestionAnswerType;
  options: string[];
  default: string;
  blocks_rows: string[];
}

export type RowStatus = "pending" | "accepted" | "edited" | "rejected" | "deferred";

export type RowDecisionStatus = Exclude<RowStatus, "pending">;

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

export interface FinalSnapshot {
  final_version: number;
  finalized_at: string;
  rows: BriefRow[];
  do_not_change: DoNotChange[];
}

export interface SessionState {
  session_id: string;
  status: SessionStatus;
  final_version: number;
  final_snapshot?: FinalSnapshot | null;
  email_text?: string;
  pdf_hash?: string;
  is_sample?: boolean;
  page_sizes?: PageSize[];
  warnings?: string[];
  sentences?: Sentence[];
  elements?: ArtworkElement[];
  sheet?: Record<string, unknown> | null;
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

// ---------------------------------------------------------------------------
// REST request & response types (backend/app/routes/sessions.py, review.py)
// ---------------------------------------------------------------------------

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

export interface IssuesResponse {
  conflicts: Conflict[];
  questions: Question[];
}

export interface BriefResponse {
  rows: BriefRow[];
  do_not_change: DoNotChange[];
}

export interface AnswersRequest {
  answers: Record<string, string>;
}

export interface AnswersResponse {
  status: SessionStatus;
}

export interface RowDecisionRequest {
  status: RowDecisionStatus;
  new_value?: string | null;
}

export interface ManualRowRequest {
  element: string;
  current_value: string;
  new_value: string;
  location: string;
  reason: string;
  theme?: string;
  element_ids?: string[];
}

export interface DoNotChangeCreateRequest {
  group: string;
  element_ids: string[];
  note?: string;
}

export interface DoNotChangeUpdateRequest {
  element_ids?: string[];
  note?: string;
}

export interface DoNotChangeMutationResponse {
  group: DoNotChange;
  do_not_change: DoNotChange[];
}

export interface DoNotChangeDeleteResponse {
  deleted: string;
  do_not_change: DoNotChange[];
}

export interface FinalizeResponse {
  final_version: number;
}

export type ExportFormat = "pdf" | "xlsx" | "csv" | "png";

// ---------------------------------------------------------------------------
// SSE analysis stream types (backend/app/graph.py, backend/app/routes/sessions.py)
// ---------------------------------------------------------------------------

export type AnalyzeStage =
  | "extract"
  | "parse_email"
  | "locate"
  | "ripple"
  | "conflicts"
  | "needs_input"
  | "ask_user"
  | "assemble"
  | "verify"
  | "review"
  | "rows_ready"
  | "finalize"
  | "done"
  | "error";

export type TerminalAnalyzeStage = "needs_input" | "rows_ready" | "done" | "error";

export interface ExtractEventPayload {
  /** Number of extracted artwork elements (not the elements array). */
  elements: number;
  warnings: string[];
}

export interface ParseEmailEventPayload {
  sentences?: Sentence[];
  changes?: EmailChange[];
  fallbacks?: string[];
}

export interface LocateEventPayload {
  locators?: Locator[];
  fallbacks?: string[];
}

export interface RippleEventPayload {
  implied?: ImpliedChange[];
  fallbacks?: string[];
}

export interface ConflictsEventPayload {
  conflicts?: Conflict[];
  questions?: Question[];
  fallbacks?: string[];
}

export interface NeedsInputEventPayload {
  conflicts: Conflict[];
  questions: Question[];
}

export interface AskUserEventPayload {
  answers?: Record<string, string>;
  fallbacks?: string[];
}

export interface AssembleEventPayload {
  rows?: BriefRow[];
  do_not_change?: DoNotChange[];
  fallbacks?: string[];
}

export interface VerifyEventPayload {
  rows?: BriefRow[];
  fallbacks?: string[];
}

export interface ReviewEventPayload {
  fallbacks?: string[];
}

export interface RowsReadyEventPayload {
  rows: BriefRow[];
  do_not_change: DoNotChange[];
}

export interface FinalizeEventPayload {
  final_version?: number;
  fallbacks?: string[];
}

export interface DoneEventPayload {
  status: SessionStatus;
}

export interface ErrorEventPayload {
  message: string;
}

export type AnalyzeEvent =
  | { stage: "extract"; payload: ExtractEventPayload }
  | { stage: "parse_email"; payload: ParseEmailEventPayload }
  | { stage: "locate"; payload: LocateEventPayload }
  | { stage: "ripple"; payload: RippleEventPayload }
  | { stage: "conflicts"; payload: ConflictsEventPayload }
  | { stage: "needs_input"; payload: NeedsInputEventPayload }
  | { stage: "ask_user"; payload: AskUserEventPayload }
  | { stage: "assemble"; payload: AssembleEventPayload }
  | { stage: "verify"; payload: VerifyEventPayload }
  | { stage: "review"; payload: ReviewEventPayload }
  | { stage: "rows_ready"; payload: RowsReadyEventPayload }
  | { stage: "finalize"; payload: FinalizeEventPayload }
  | { stage: "done"; payload: DoneEventPayload }
  | { stage: "error"; payload: ErrorEventPayload };

// ---------------------------------------------------------------------------
// UI workflow navigation
// ---------------------------------------------------------------------------

export type WorkflowStepId = "upload" | "analyze" | "review" | "export";
