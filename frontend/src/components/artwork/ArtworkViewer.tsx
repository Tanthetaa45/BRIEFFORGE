/*
 * WHAT THIS FILE IS FOR
 *   Shows one artwork page as an image with every extracted element drawn as a box on top.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Page image from GET /sessions/{id}/pages/{n}.png (getPageImageUrl in lib/api.ts); boxes projected with lib/artwork-coords.ts.
 *
 * ON THE FRONTEND
 *   The artwork picture with clickable, colour-coded element boxes and page navigation.
 */
"use client";

import {
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  ImageOff,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { getPageImageUrl } from "@/lib/api";
import {
  ELEMENT_CATEGORIES,
  getElementCategory,
  projectBBoxToPercent,
} from "@/lib/artwork-coords";
import type { ElementVisualCategory } from "@/lib/artwork-coords";
import type { ArtworkElement, PageSize } from "@/lib/types";

const VIEWER_DPI = 150;

const OVERLAY_STYLES: Record<
  ElementVisualCategory,
  { idle: string; selected: string; swatch: string }
> = {
  pdf_text: {
    idle: "border border-sky-600/75 bg-sky-500/10 hover:bg-sky-500/20",
    selected: "border-2 border-sky-600 bg-sky-500/25 ring-2 ring-sky-500/40",
    swatch: "border border-sky-600 bg-sky-500/25",
  },
  ocr_text: {
    idle: "border border-amber-600/80 bg-amber-500/12 hover:bg-amber-500/22",
    selected: "border-2 border-amber-600 bg-amber-500/28 ring-2 ring-amber-500/40",
    swatch: "border border-amber-600 bg-amber-500/25",
  },
  vision_graphic: {
    idle: "border border-violet-600/80 bg-violet-500/12 hover:bg-violet-500/22",
    selected: "border-2 border-violet-600 bg-violet-500/28 ring-2 ring-violet-500/40",
    swatch: "border border-violet-600 bg-violet-500/25",
  },
  geometry: {
    idle: "border border-emerald-600/80 bg-emerald-500/10 hover:bg-emerald-500/20",
    selected: "border-2 border-emerald-600 bg-emerald-500/25 ring-2 ring-emerald-500/40",
    swatch: "border border-emerald-600 bg-emerald-500/25",
  },
  dieline: {
    idle: "border border-dashed border-zinc-500/70 bg-zinc-500/5 hover:bg-zinc-500/15",
    selected: "border-2 border-dashed border-zinc-600 bg-zinc-500/20 ring-2 ring-zinc-500/35",
    swatch: "border border-dashed border-zinc-500 bg-zinc-500/15",
  },
};

const CATEGORY_LABEL_MAP: Record<ElementVisualCategory, string> = {
  pdf_text: "PDF Text",
  ocr_text: "OCR Text",
  vision_graphic: "Vision Graphic",
  geometry: "Geometry",
  dieline: "Dieline",
};

interface ArtworkViewerProps {
  sessionId: string;
  pageNumber: number;
  pageCount: number;
  pageSize: PageSize | undefined;
  visibleElements: ArtworkElement[];
  selectedElementId: string | null;
  extractionCompleted: boolean;
  elementsLoading: boolean;
  onPageChange: (nextPage: number) => void;
  onSelectElement: (elementId: string) => void;
}

export function ArtworkViewer({
  sessionId,
  pageNumber,
  pageCount,
  pageSize,
  visibleElements,
  selectedElementId,
  extractionCompleted,
  elementsLoading,
  onPageChange,
  onSelectElement,
}: ArtworkViewerProps) {
  const [showOverlays, setShowOverlays] = useState(true);
  const [pageUrls, setPageUrls] = useState<Record<string, string>>({});
  const [pageErrors, setPageErrors] = useState<Record<string, string>>({});
  const [retryNonce, setRetryNonce] = useState(0);

  // Track created object URLs for the current session so every URL is revoked on session change/unmount.
  const objectUrlsRef = useRef<string[]>([]);

  useEffect(() => {
    const urlsToRevoke = objectUrlsRef;
    return () => {
      for (const url of urlsToRevoke.current) {
        URL.revokeObjectURL(url);
      }
      urlsToRevoke.current = [];
    };
  }, [sessionId]);

  const canFetchPage = pageCount > 0 && pageNumber >= 1 && pageNumber <= pageCount;
  const cacheKey = `${sessionId}:${pageNumber}`;
  const imageUrl = canFetchPage ? (pageUrls[cacheKey] ?? null) : null;
  const pageError = canFetchPage ? (pageErrors[cacheKey] ?? null) : null;
  const isFetchingPage = canFetchPage && !imageUrl && !pageError;

  useEffect(() => {
    if (!canFetchPage || imageUrl) {
      return;
    }

    const controller = new AbortController();
    let active = true;

    async function loadPage() {
      try {
        const res = await fetch(getPageImageUrl(sessionId, pageNumber, VIEWER_DPI), {
          signal: controller.signal,
        });
        if (!active) return;

        if (!res.ok) {
          setPageErrors((prev) => ({
            ...prev,
            [cacheKey]: `Could not render artwork page ${pageNumber} (HTTP ${res.status}).`,
          }));
          return;
        }

        const blob = await res.blob();
        if (!active) return;

        const objectUrl = URL.createObjectURL(blob);
        objectUrlsRef.current.push(objectUrl);

        setPageUrls((prev) => ({ ...prev, [cacheKey]: objectUrl }));
        setPageErrors((prev) => {
          if (!(cacheKey in prev)) return prev;
          const next = { ...prev };
          delete next[cacheKey];
          return next;
        });
      } catch (err) {
        if (!active) return;
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setPageErrors((prev) => ({
          ...prev,
          [cacheKey]: `Unable to load artwork page ${pageNumber}. Check backend connectivity.`,
        }));
      }
    }

    void loadPage();

    return () => {
      active = false;
      controller.abort();
    };
  }, [canFetchPage, imageUrl, sessionId, pageNumber, cacheKey, retryNonce]);

  const projectedOverlays = useMemo(() => {
    if (!pageSize) return [];
    const items: {
      element: ArtworkElement;
      category: ElementVisualCategory;
      box: { left: number; top: number; width: number; height: number };
      isSelected: boolean;
    }[] = [];

    for (const element of visibleElements) {
      const box = projectBBoxToPercent(element.bbox, pageSize);
      if (!box) continue;
      items.push({
        element,
        category: getElementCategory(element),
        box,
        isSelected: element.id === selectedElementId,
      });
    }
    return items;
  }, [visibleElements, pageSize, selectedElementId]);

  const handleRetryPage = () => {
    setPageErrors((prev) => {
      if (!(cacheKey in prev)) return prev;
      const next = { ...prev };
      delete next[cacheKey];
      return next;
    });
    setRetryNonce((n) => n + 1);
  };

  return (
    <Card className="overflow-hidden">
      <CardHeader
        title="Artwork Viewer"
        description={
          pageSize
            ? `Page ${pageNumber} · ${pageSize.width.toFixed(0)} × ${pageSize.height.toFixed(0)} pt`
            : "Rendered packaging artwork with PDF-point bounding-box overlays."
        }
        badge={
          pageCount > 0 ? (
            <Badge tone="neutral">
              Page {pageNumber} of {pageCount}
            </Badge>
          ) : null
        }
        action={
          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              variant="secondary"
              size="sm"
              icon={showOverlays ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
              onClick={() => setShowOverlays((v) => !v)}
              aria-pressed={showOverlays}
            >
              {showOverlays ? "Overlays On" : "Overlays Off"}
            </Button>

            {pageCount > 1 ? (
              <div
                className="inline-flex items-center gap-1"
                role="group"
                aria-label="Artwork page navigation"
              >
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={pageNumber <= 1}
                  onClick={() => onPageChange(Math.max(1, pageNumber - 1))}
                  aria-label="Previous artwork page"
                  icon={<ChevronLeft className="h-3.5 w-3.5" />}
                >
                  Prev
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={pageNumber >= pageCount}
                  onClick={() => onPageChange(Math.min(pageCount, pageNumber + 1))}
                  aria-label="Next artwork page"
                  icon={<ChevronRight className="h-3.5 w-3.5" />}
                >
                  Next
                </Button>
              </div>
            ) : null}
          </div>
        }
      />

      {/* Compact Overlay Legend */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-muted bg-surface-secondary px-5 py-2.5 text-[11px] text-ink-secondary">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5" aria-label="Overlay legend">
          {ELEMENT_CATEGORIES.map((cat) => (
            <span key={cat.id} className="inline-flex items-center gap-1.5">
              <span
                className={`inline-block h-2.5 w-2.5 rounded-[2px] ${OVERLAY_STYLES[cat.id].swatch}`}
                aria-hidden="true"
              />
              <span>{cat.label}</span>
            </span>
          ))}
        </div>

        <span className="font-mono text-[11px] text-ink-muted">
          {elementsLoading
            ? "Loading elements…"
            : `${projectedOverlays.length} shown on page ${pageNumber}`}
        </span>
      </div>

      {/* Artwork Stage */}
      <div className="flex min-h-[340px] items-center justify-center bg-surface-secondary p-4 sm:p-6">
        {pageCount === 0 ? (
          <div className="flex max-w-sm flex-col items-center gap-2 text-center text-xs text-ink-muted">
            {!extractionCompleted ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin text-accent-text" />
                <p className="font-medium text-ink">Waiting for artwork extraction…</p>
                <p>
                  The rendered artwork preview and element overlays will appear as soon as the
                  extract stage completes.
                </p>
              </>
            ) : (
              <>
                <ImageOff className="h-5 w-5 text-ink-subtle" />
                <p className="font-medium text-ink">No artwork pages available</p>
                <p>Page dimensions were not returned for this document.</p>
              </>
            )}
          </div>
        ) : pageError ? (
          <div className="w-full max-w-md">
            <Alert
              tone="error"
              title={`Could not load page ${pageNumber}`}
              action={
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<RefreshCw className="h-3.5 w-3.5" />}
                  onClick={handleRetryPage}
                >
                  Retry
                </Button>
              }
            >
              {pageError}
            </Alert>
          </div>
        ) : isFetchingPage || !imageUrl ? (
          <div className="flex items-center gap-2.5 text-xs text-ink-secondary">
            <Loader2 className="h-4 w-4 animate-spin text-accent-text" />
            <span>Rendering artwork page {pageNumber}…</span>
          </div>
        ) : (
          /* Single shared positioned container so image and percentage overlays scale identically */
          <div className="relative inline-block max-w-full align-top">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={imageUrl}
              alt={`Packaging artwork page ${pageNumber} of ${pageCount}`}
              className="block h-auto max-w-full select-none rounded-sm shadow-sm"
            />

            {showOverlays && pageSize ? (
              <div
                className="absolute inset-0"
                aria-label={`Detected artwork elements on page ${pageNumber}`}
              >
                {projectedOverlays.map(({ element, category, box, isSelected }) => {
                  const styleSet = OVERLAY_STYLES[category];
                  const snippet = element.text.trim()
                    ? ` — ${element.text.trim().slice(0, 60)}`
                    : "";

                  return (
                    <button
                      key={element.id}
                      type="button"
                      onClick={() => onSelectElement(element.id)}
                      aria-pressed={isSelected}
                      aria-label={`${element.id} (${CATEGORY_LABEL_MAP[category]}, ${element.panel} panel)${snippet}`}
                      style={{
                        left: `${box.left}%`,
                        top: `${box.top}%`,
                        width: `${box.width}%`,
                        height: `${box.height}%`,
                      }}
                      className={`absolute box-border cursor-pointer transition-colors focus-visible:z-30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus ${
                        isSelected ? `z-20 ${styleSet.selected}` : `z-10 ${styleSet.idle}`
                      }`}
                    >
                      {/* Expanded invisible hit target for tiny boxes without altering visual boundary */}
                      <span className="absolute -inset-1.5" aria-hidden="true" />
                      {isSelected ? (
                        <span className="pointer-events-none absolute -top-5 left-0 whitespace-nowrap rounded bg-accent px-1.5 py-0.5 font-mono text-[10px] font-semibold text-accent-fg shadow-xs">
                          {element.id}
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            ) : null}
          </div>
        )}
      </div>
    </Card>
  );
}
