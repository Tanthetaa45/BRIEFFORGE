"""
WHAT THIS FILE IS FOR
  Every data shape in BriefForge, defined once with Pydantic v2. The same classes are used as
  (1) the JSON schema the LLM must answer in, (2) the API request/response bodies, and
  (3) the pipeline state the LangGraph agent passes between stages. Change a field here and it
  changes everywhere — which is why this is a shared, frozen file (see docs/CONTRACTS.md).

WHERE IT SITS IN THE WORKFLOW
  The objects flow through the pipeline in this order:
    extract.py      -> ArtworkElement (+ BBox, TextLine), Panel
    email_parser.py -> Sentence, EmailChange                (C1..Cn)
    locator.py      -> Locator                              (which elements each change hits)
    ripple.py       -> ImpliedChange                        (I1..In, changes the email forgot)
    conflicts.py    -> Conflict, Question                   (K1.., Q1..)
    assemble.py     -> BriefRow, DoNotChange                (R1.. = the six-column brief)
    verify.py       -> BriefRow (checked, flagged)
    routes/*        -> JSON of all of the above to the frontend
  tests/fixtures/sample_state.json holds one instance of each for the sample carton.

ON THE FRONTEND
  Everything the user sees is one of these objects rendered:
    ArtworkElement.bbox  -> highlight boxes on the artwork viewer
    EmailChange          -> "Changes found" tab (with the quoted email sentence)
    Conflict             -> "Email says / Artwork says" cards on the Conflicts tab
    Question             -> question cards with a pre-selected default
    BriefRow             -> one row of the six-column review table (Element | Current value |
                            New value | Location | Reason | Source) with badges and accept/edit/reject
    DoNotChange          -> the grouped "Do not change" drawer
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class BBox(BaseModel):
    """Rectangle in PDF points, origin top-left (same as PyMuPDF). UI: px = pt * dpi / 72."""
    x0: float
    y0: float
    x1: float
    y1: float

    def union(self, o: "BBox") -> "BBox":
        # Smallest box containing both (used to grow a block's box line by line).
        return BBox(x0=min(self.x0, o.x0), y0=min(self.y0, o.y0), x1=max(self.x1, o.x1), y1=max(self.y1, o.y1))

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


class TextLine(BaseModel):
    """One printed line inside an element; lets the UI highlight just the line holding a phrase."""
    text: str
    bbox: BBox


# text = live copy (or OCR) · barcode = detected bars · image = photograph · dieline = printer/fold marks
# graphic = logo / certification mark / badge / icon / illustration found by the vision pass
ElementKind = Literal["text", "barcode", "image", "dieline", "graphic"]


class ArtworkElement(BaseModel):
    """One thing on the pack, as extracted from the PDF. The ONLY source for current values and locations."""
    id: str                         # E001.. — the closed-world IDs the LLM must choose from
    page: int                       # 1-based
    panel: str = "unknown"          # front, back, left, right, top_flap_back, glue_flap...
    kind: ElementKind = "text"
    text: str = ""                  # exact characters as printed (curly quotes, & kept)
    search_text: str = ""           # normalised copy used only for matching
    bbox: BBox
    lines: list[TextLine] = Field(default_factory=list)
    font_size: float = 0.0
    source: Literal["pdf", "ocr", "geometry", "vision"] = "pdf"   # how we know: live text, OCR, shapes, AI vision
    confidence: float = 1.0


class Panel(BaseModel):
    """A named region of the dieline; every element belongs to the panel containing its centre."""
    name: str
    page: int
    bbox: BBox
    label_source: Literal["dieline_label", "heuristic", "unknown"] = "unknown"   # how we got the name


class Sentence(BaseModel):
    """One numbered email sentence (S1..). Rows cite these so the brief is traceable to the email."""
    id: str
    text: str
    start: int                      # character offsets into the email: email[start:end] == text
    end: int


class EmailChange(BaseModel):
    """One ATOMIC change the email asks for (C1..). 'oil and honey' in one sentence = two changes."""
    id: str
    theme: Literal["weight", "recipe", "copy", "barcode", "other"] = "other"   # UI groups by theme
    action: Literal["replace", "remove", "add", "leave_empty"]
    target_description: str         # plain words: "Net weight", "Tagline"
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    source_sentence_ids: list[str] = Field(default_factory=list)
    source_quote: str               # MUST be an exact substring of the email (checked in code)
    certainty: float = 1.0


class Locator(BaseModel):
    """Where one change lands on the artwork (all occurrences)."""
    change_id: str
    element_ids: list[str] = Field(default_factory=list)
    matched_text: dict[str, str] = Field(default_factory=dict)  # element_id -> exact substring on artwork
    match_method: Literal["exact", "fuzzy", "semantic", "adjudicated", "geometry", "none"] = "none"
    confidence: float = 0.0
    not_found: bool = False          # True -> becomes a visible not_found Conflict, never a silent skip
    multiple_occurrences: bool = False


class ImpliedChange(BaseModel):
    """A change the email did not mention but that follows from it (I1..)."""
    id: str
    rule_id: str                      # R-WEIGHT-02 ... or "LLM" for AI-suggested
    trigger_change_id: Optional[str] = None
    element: str
    element_ids: list[str] = Field(default_factory=list)
    current_value: str = ""
    new_value: str
    reason: str                       # one plain sentence a designer understands
    origin: Literal["implied", "ai_suggested"] = "implied"
    confidence: float = 0.9           # AI suggestions are capped at 0.7
    informational: bool = False       # e.g. "allergen statement: no change expected, confirm"
    needs_question: Optional[str] = None   # question id this row depends on


class Conflict(BaseModel):
    """A disagreement between email, artwork and content sheet that a human must resolve (K1..)."""
    id: str
    change_id: Optional[str] = None
    kind: Literal["value_mismatch", "not_found", "ambiguous", "sheet_vs_artwork",
                  "instruction_overlap", "text_fidelity", "claim_conflict"]
    description: str
    evidence: dict[str, str] = Field(default_factory=dict)   # {"email": ..., "artwork": ..., "sheet_cell": ...}
    element_ids: list[str] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    default_option: str = ""
    blocking: bool = True             # blocking conflicts pause the graph at ask_user


class Question(BaseModel):
    """A follow-up question for information nobody provided (Q1..). Always has a default."""
    id: str
    prompt: str
    why_we_ask: str
    rule_id: Optional[str] = None
    answer_type: Literal["choice", "text"] = "choice"
    options: list[str] = Field(default_factory=list)
    default: str
    blocks_rows: list[str] = Field(default_factory=list)   # rows that stay flagged until answered


RowStatus = Literal["pending", "accepted", "edited", "rejected", "deferred"]
RowOrigin = Literal["requested", "implied", "ai_suggested", "from_answer", "manual"]


class BriefRow(BaseModel):
    """One row of the final brief: the six required columns plus trust metadata (R1..)."""
    id: str
    origin: RowOrigin                 # badge: Requested / Implied / AI-suggested / From your answer
    theme: str = "other"
    element: str                      # column 1
    current_value: str                # column 2 — from extraction, never from the LLM
    new_value: str                    # column 3 — or REMOVE / LEAVE EMPTY / TBD
    location: str                     # column 4 — "Back panel, page 1"
    element_ids: list[str] = Field(default_factory=list)
    reason: str                       # column 5
    source: str                       # column 6 — email sentence, user answer or rule id
    rule_id: Optional[str] = None
    match_method: str = ""
    confidence: float = 1.0
    status: RowStatus = "pending"     # Finalize is blocked while any row is pending
    flags: list[str] = Field(default_factory=list)   # default_applied, low_confidence, informational...


class DoNotChange(BaseModel):
    """A group of elements the designer must leave alone (brand identity, nutrition, dieline marks...)."""
    group: str
    element_ids: list[str] = Field(default_factory=list)
    items: list[str] = Field(default_factory=list)   # short text of each element, for display
    note: str = ""
