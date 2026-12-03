/*
 * WHAT THIS FILE IS FOR
 *   Filterable list of the extracted artwork elements (id, text, kind, panel, confidence, bbox).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Elements from GET /sessions/{id}/elements via the session state; categories from lib/artwork-coords.ts.
 *
 * ON THE FRONTEND
 *   The element list beside the artwork: filter by category, click to highlight on the page.
 */
"use client";

import { Crosshair, Eye, Layers, Loader2, RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import {
  ELEMENT_CATEGORIES,
  formatBBox,
  formatConfidence,
  getElementCategory,
} from "@/lib/artwork-coords";
import type { ElementVisualCategory } from "@/lib/artwork-coords";
import type { ArtworkElement } from "@/lib/types";

const CATEGORY_BADGE_TONE: Record<
  ElementVisualCategory,
  "accent" | "warning" | "success" | "neutral"
> = {
  pdf_text: "accent",
  ocr_text: "warning",
  vision_graphic: "accent",
  geometry: "success",
  dieline: "neutral",
};

const CATEGORY_LABEL: Record<ElementVisualCategory, string> = {
  pdf_text: "PDF Text",
  ocr_text: "OCR Text",
  vision_graphic: "Vision Graphic",
  geometry: "Geometry",
  dieline: "Dieline",
};

interface ElementInspectorProps {
  allElements: ArtworkElement[];
  filteredElements: ArtworkElement[];
  selectedElement: ArtworkElement | null;
  selectedIsHiddenByFilter: boolean;
  filterRevealNotice?: string | null;
  categoryFilter: ElementVisualCategory | "all";
  showDieline: boolean;
  elementsHydrated: boolean;
  elementsLoading: boolean;
  onSelectElement: (element: ArtworkElement) => void;
  onCategoryFilterChange: (next: ElementVisualCategory | "all") => void;
  onToggleDieline: () => void;
  onRevealSelectedElement: () => void;
  onDismissRevealNotice?: () => void;
  onRefreshElements: () => void;
}

export function ElementInspector({
  allElements,
  filteredElements,
  selectedElement,
  selectedIsHiddenByFilter,
  filterRevealNotice = null,
  categoryFilter,
  showDieline,
  elementsHydrated,
  elementsLoading,
  onSelectElement,
  onCategoryFilterChange,
  onToggleDieline,
  onRevealSelectedElement,
  onDismissRevealNotice,
  onRefreshElements,
}: ElementInspectorProps) {
  const countsByCategory: Record<ElementVisualCategory, number> = {
    pdf_text: 0,
    ocr_text: 0,
    vision_graphic: 0,
    geometry: 0,
    dieline: 0,
  };
  for (const el of allElements) {
    countsByCategory[getElementCategory(el)] += 1;
  }

  const selectedCategory = selectedElement ? getElementCategory(selectedElement) : null;
  const selectedWidthPt = selectedElement
    ? Math.max(0, selectedElement.bbox.x1 - selectedElement.bbox.x0)
    : 0;
  const selectedHeightPt = selectedElement
    ? Math.max(0, selectedElement.bbox.y1 - selectedElement.bbox.y0)
    : 0;
  const showSearchText =
    selectedElement !== null &&
    selectedElement.search_text.trim().length > 0 &&
    selectedElement.search_text.trim() !== selectedElement.text.trim().toLowerCase();

  return (
    <Card className="flex flex-col">
      <CardHeader
        title="Element Inspector"
        description="Click an overlay or list item to inspect extracted metadata."
        badge={
          elementsHydrated ? <Badge tone="neutral">{allElements.length}</Badge> : null
        }
        action={
          !elementsHydrated ? (
            <Button
              variant="secondary"
              size="sm"
              loading={elementsLoading}
              icon={<RefreshCw className="h-3.5 w-3.5" />}
              onClick={onRefreshElements}
            >
              Load
            </Button>
          ) : null
        }
      />

      {/* Selected Element Details */}
      <div className="border-b border-line-muted p-4">
        {selectedElement && selectedCategory ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-xs font-semibold text-ink">
                  {selectedElement.id}
                </span>
                <Badge tone={CATEGORY_BADGE_TONE[selectedCategory]}>
                  {CATEGORY_LABEL[selectedCategory]}
                </Badge>
              </div>
              <span className="font-mono text-[11px] text-ink-muted">
                {formatConfidence(selectedElement.confidence)} confidence
              </span>
            </div>

            {filterRevealNotice ? (
              <div
                role="status"
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-info-border bg-info-bg px-3 py-2 text-[11px] text-info-text"
              >
                <span>{filterRevealNotice}</span>
                {onDismissRevealNotice ? (
                  <button
                    type="button"
                    onClick={onDismissRevealNotice}
                    className="font-semibold underline underline-offset-2 cursor-pointer"
                  >
                    Dismiss
                  </button>
                ) : null}
              </div>
            ) : null}

            {selectedIsHiddenByFilter ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warning-border bg-warning-bg px-3 py-2 text-[11px] text-warning-text">
                <span>Hidden by current filter</span>
                <button
                  type="button"
                  onClick={onRevealSelectedElement}
                  className="inline-flex items-center gap-1 font-semibold underline underline-offset-2 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus"
                >
                  <Eye className="h-3 w-3" />
                  Show on artwork
                </button>
              </div>
            ) : null}

            <div className="space-y-1">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                Extracted Text
              </p>
              {selectedElement.text.trim() ? (
                <p className="break-words rounded-lg border border-line bg-surface-secondary px-3 py-2 text-xs leading-relaxed text-ink">
                  {selectedElement.text}
                </p>
              ) : (
                <p className="rounded-lg border border-dashed border-line bg-surface-secondary px-3 py-2 text-xs italic text-ink-muted">
                  No live text extracted for this element.
                </p>
              )}
            </div>

            {showSearchText ? (
              <div className="space-y-1">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                  Normalized Search Text
                </p>
                <p className="break-words rounded-lg border border-line bg-surface-secondary px-3 py-1.5 font-mono text-[11px] text-ink-secondary">
                  {selectedElement.search_text}
                </p>
              </div>
            ) : null}

            <dl className="grid grid-cols-2 gap-2 text-xs">
              <div className="rounded-md border border-line-muted bg-surface-secondary px-2.5 py-1.5">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                  Kind
                </dt>
                <dd className="mt-0.5 font-mono text-[11px] text-ink">{selectedElement.kind}</dd>
              </div>
              <div className="rounded-md border border-line-muted bg-surface-secondary px-2.5 py-1.5">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                  Source
                </dt>
                <dd className="mt-0.5 font-mono text-[11px] text-ink">{selectedElement.source}</dd>
              </div>
              <div className="rounded-md border border-line-muted bg-surface-secondary px-2.5 py-1.5">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                  Page &amp; Panel
                </dt>
                <dd className="mt-0.5 break-words font-mono text-[11px] text-ink">
                  p.{selectedElement.page} · {selectedElement.panel}
                </dd>
              </div>
              <div className="rounded-md border border-line-muted bg-surface-secondary px-2.5 py-1.5">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                  Size
                </dt>
                <dd className="mt-0.5 font-mono text-[11px] text-ink">
                  {selectedWidthPt.toFixed(1)} × {selectedHeightPt.toFixed(1)} pt
                  {selectedElement.font_size > 0
                    ? ` · ${selectedElement.font_size.toFixed(1)}pt font`
                    : ""}
                </dd>
              </div>
              <div className="col-span-2 rounded-md border border-line-muted bg-surface-secondary px-2.5 py-1.5">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                  Bounding Box (PDF Points)
                </dt>
                <dd className="mt-0.5 break-words font-mono text-[11px] text-ink-secondary">
                  {formatBBox(selectedElement.bbox)}
                </dd>
              </div>
            </dl>
          </div>
        ) : (
          <div className="flex items-start gap-2.5 text-xs text-ink-muted">
            <Crosshair className="mt-0.5 h-4 w-4 shrink-0 text-ink-subtle" />
            <p>
              Select a bounding box on the artwork or choose an element below to inspect its text,
              source, confidence, panel, and PDF coordinates.
            </p>
          </div>
        )}
      </div>

      {/* Category Filter Bar */}
      <div className="space-y-2 border-b border-line-muted bg-surface-secondary px-4 py-3">
        <div
          className="flex flex-wrap items-center gap-1.5"
          role="group"
          aria-label="Filter artwork elements by category"
        >
          <button
            type="button"
            onClick={() => onCategoryFilterChange("all")}
            aria-pressed={categoryFilter === "all"}
            className={`rounded-md border px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus ${
              categoryFilter === "all"
                ? "border-accent-border bg-accent-soft text-accent-text"
                : "border-line bg-surface text-ink-secondary hover:bg-surface-hover"
            }`}
          >
            All ({showDieline ? allElements.length : allElements.length - countsByCategory.dieline})
          </button>

          {ELEMENT_CATEGORIES.filter((c) => c.id !== "dieline").map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => onCategoryFilterChange(cat.id)}
              aria-pressed={categoryFilter === cat.id}
              className={`rounded-md border px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus ${
                categoryFilter === cat.id
                  ? "border-accent-border bg-accent-soft text-accent-text"
                  : "border-line bg-surface text-ink-secondary hover:bg-surface-hover"
              }`}
            >
              {cat.shortLabel} ({countsByCategory[cat.id]})
            </button>
          ))}
        </div>

        {countsByCategory.dieline > 0 ? (
          <label className="inline-flex items-center gap-2 text-[11px] text-ink-muted cursor-pointer select-none">
            <input
              type="checkbox"
              checked={showDieline || categoryFilter === "dieline"}
              onChange={onToggleDieline}
              className="h-3.5 w-3.5 rounded border-line-strong accent-accent"
            />
            <span>Include dieline / printer marks ({countsByCategory.dieline})</span>
          </label>
        ) : null}
      </div>

      {/* Scrollable Element List */}
      <div className="max-h-[340px] overflow-y-auto">
        {elementsLoading && !elementsHydrated ? (
          <div className="flex items-center gap-2 p-4 text-xs text-ink-muted">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-accent-text" />
            <span>Loading extracted elements…</span>
          </div>
        ) : filteredElements.length === 0 ? (
          <div className="flex items-center gap-2 p-4 text-xs text-ink-muted">
            <Layers className="h-3.5 w-3.5 text-ink-subtle shrink-0" />
            <span>
              {allElements.length === 0
                ? "No artwork elements extracted yet."
                : "No elements match the active filter."}
            </span>
          </div>
        ) : (
          <ul className="divide-y divide-line-muted" aria-label="Extracted artwork elements">
            {filteredElements.map((element) => {
              const category = getElementCategory(element);
              const isSelected = selectedElement?.id === element.id;
              return (
                <li key={element.id}>
                  <button
                    type="button"
                    onClick={() => onSelectElement(element)}
                    aria-pressed={isSelected}
                    className={`flex w-full items-start justify-between gap-2 px-4 py-2.5 text-left transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring-focus ${
                      isSelected ? "bg-accent-soft" : "hover:bg-surface-hover"
                    }`}
                  >
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`font-mono text-[11px] font-semibold ${
                            isSelected ? "text-accent-text" : "text-ink"
                          }`}
                        >
                          {element.id}
                        </span>
                        <span className="truncate font-mono text-[10px] text-ink-subtle">
                          p.{element.page} · {element.panel}
                        </span>
                      </div>
                      <p className="truncate text-xs text-ink-secondary">
                        {element.text.trim() || `[${element.kind}]`}
                      </p>
                    </div>
                    <Badge tone={CATEGORY_BADGE_TONE[category]} className="shrink-0">
                      {element.source}
                    </Badge>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Card>
  );
}
