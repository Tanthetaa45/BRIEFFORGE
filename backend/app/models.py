"""Pydantic v2 models: one definition for LLM schemas, API contracts and persisted state."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class BBox(BaseModel):
    """PDF points, origin top-left."""
    x0: float
    y0: float
    x1: float
    y1: float

    def union(self, o: "BBox") -> "BBox":
        return BBox(x0=min(self.x0, o.x0), y0=min(self.y0, o.y0), x1=max(self.x1, o.x1), y1=max(self.y1, o.y1))

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


class TextLine(BaseModel):
    text: str
    bbox: BBox


ElementKind = Literal["text", "barcode", "image", "dieline"]


class ArtworkElement(BaseModel):
    id: str
    page: int
    panel: str = "unknown"
    kind: ElementKind = "text"
    text: str = ""
    search_text: str = ""          # normalised copy used only for matching
    bbox: BBox
    lines: list[TextLine] = Field(default_factory=list)
    font_size: float = 0.0
    source: Literal["pdf", "ocr", "geometry"] = "pdf"
    confidence: float = 1.0


class Panel(BaseModel):
    name: str
    page: int
    bbox: BBox
    label_source: Literal["dieline_label", "heuristic", "unknown"] = "unknown"


class Sentence(BaseModel):
    id: str
    text: str
    start: int
    end: int


class EmailChange(BaseModel):
    id: str
    theme: Literal["weight", "recipe", "copy", "barcode", "other"] = "other"
    action: Literal["replace", "remove", "add", "leave_empty"]
    target_description: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    source_sentence_ids: list[str] = Field(default_factory=list)
    source_quote: str
    certainty: float = 1.0


class Locator(BaseModel):
    change_id: str
    element_ids: list[str] = Field(default_factory=list)
    matched_text: dict[str, str] = Field(default_factory=dict)  # element_id -> exact substring on artwork
    match_method: Literal["exact", "fuzzy", "semantic", "adjudicated", "geometry", "none"] = "none"
    confidence: float = 0.0
    not_found: bool = False
    multiple_occurrences: bool = False


class ImpliedChange(BaseModel):
    id: str
    rule_id: str                      # R-WEIGHT-02 ... or "LLM"
    trigger_change_id: Optional[str] = None
    element: str
    element_ids: list[str] = Field(default_factory=list)
    current_value: str = ""
    new_value: str
    reason: str
    origin: Literal["implied", "ai_suggested"] = "implied"
    confidence: float = 0.9
    informational: bool = False
    needs_question: Optional[str] = None   # question id this row depends on


class Conflict(BaseModel):
    id: str
    change_id: Optional[str] = None
    kind: Literal["value_mismatch", "not_found", "ambiguous", "sheet_vs_artwork",
                  "instruction_overlap", "text_fidelity", "claim_conflict"]
    description: str
    evidence: dict[str, str] = Field(default_factory=dict)
    element_ids: list[str] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    default_option: str = ""
    blocking: bool = True


class Question(BaseModel):
    id: str
    prompt: str
    why_we_ask: str
    rule_id: Optional[str] = None
    answer_type: Literal["choice", "text"] = "choice"
    options: list[str] = Field(default_factory=list)
    default: str
    blocks_rows: list[str] = Field(default_factory=list)


RowStatus = Literal["pending", "accepted", "edited", "rejected", "deferred"]
RowOrigin = Literal["requested", "implied", "ai_suggested", "from_answer", "manual"]


class BriefRow(BaseModel):
    id: str
    origin: RowOrigin
    theme: str = "other"
    element: str
    current_value: str
    new_value: str
    location: str
    element_ids: list[str] = Field(default_factory=list)
    reason: str
    source: str
    rule_id: Optional[str] = None
    match_method: str = ""
    confidence: float = 1.0
    status: RowStatus = "pending"
    flags: list[str] = Field(default_factory=list)


class DoNotChange(BaseModel):
    group: str
    element_ids: list[str] = Field(default_factory=list)
    items: list[str] = Field(default_factory=list)
    note: str = ""
