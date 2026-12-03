/*
 * WHAT THIS FILE IS FOR
 *   Geometry and categories for drawing elements on the artwork: PDF-point bbox -> percentage box,
 *   element category (text, nutrition, barcode...), filters and formatting helpers.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by ArtworkViewer and ElementInspector.
 *
 * ON THE FRONTEND
 *   Where the element boxes sit on the page image and how they are coloured.
 */
import type { ArtworkElement, BBox, PageSize } from "./types";

export type ElementVisualCategory =
  | "pdf_text"
  | "ocr_text"
  | "vision_graphic"
  | "geometry"
  | "dieline";

export interface ProjectedBoxPercent {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface CategoryMeta {
  id: ElementVisualCategory;
  label: string;
  shortLabel: string;
  description: string;
}

export const ELEMENT_CATEGORIES: CategoryMeta[] = [
  {
    id: "pdf_text",
    label: "PDF Text",
    shortLabel: "PDF",
    description: "Selectable live text extracted directly from the PDF",
  },
  {
    id: "ocr_text",
    label: "OCR Text",
    shortLabel: "OCR",
    description: "Text transcribed from outlined or rasterized artwork",
  },
  {
    id: "vision_graphic",
    label: "Vision Graphic",
    shortLabel: "Vision",
    description: "Logos, marks, icons, and badges detected by Gemini Vision",
  },
  {
    id: "geometry",
    label: "Geometry",
    shortLabel: "Geom",
    description: "Vector barcodes and embedded raster images",
  },
  {
    id: "dieline",
    label: "Dieline",
    shortLabel: "Dieline",
    description: "Printer, fold, and panel production marks",
  },
];

/**
 * Classify an artwork element with strict precedence:
 * 1. Dieline (`kind === "dieline"`) — always wins even if `source === "geometry"`
 * 2. Vision graphic (`source === "vision" || kind === "graphic"`)
 * 3. OCR text (`source === "ocr"`)
 * 4. Selectable PDF text (`kind === "text" && source === "pdf"`)
 * 5. Geometry (barcodes, images, and remaining geometric detections)
 */
export function getElementCategory(element: ArtworkElement): ElementVisualCategory {
  if (element.kind === "dieline") {
    return "dieline";
  }
  if (element.source === "vision" || element.kind === "graphic") {
    return "vision_graphic";
  }
  if (element.source === "ocr") {
    return "ocr_text";
  }
  if (element.kind === "text" && element.source === "pdf") {
    return "pdf_text";
  }
  return "geometry";
}

function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

/**
 * Project a PDF-point bounding box (top-left origin) onto percentage coordinates [0..100]
 * relative to `pageSize` (in PDF points). Clamps out-of-bounds coordinates safely and
 * returns null for invalid page sizes or degenerate boxes.
 */
export function projectBBoxToPercent(
  bbox: BBox,
  pageSize: PageSize | undefined,
): ProjectedBoxPercent | null {
  if (
    !pageSize ||
    !Number.isFinite(pageSize.width) ||
    !Number.isFinite(pageSize.height) ||
    pageSize.width <= 0 ||
    pageSize.height <= 0
  ) {
    return null;
  }

  const x0 = clamp(bbox.x0, 0, pageSize.width);
  const y0 = clamp(bbox.y0, 0, pageSize.height);
  const x1 = clamp(bbox.x1, 0, pageSize.width);
  const y1 = clamp(bbox.y1, 0, pageSize.height);

  if (x1 <= x0 || y1 <= y0) {
    return null;
  }

  return {
    left: (x0 / pageSize.width) * 100,
    top: (y0 / pageSize.height) * 100,
    width: ((x1 - x0) / pageSize.width) * 100,
    height: ((y1 - y0) / pageSize.height) * 100,
  };
}

export function isElementVisibleWithFilter(
  element: ArtworkElement,
  categoryFilter: ElementVisualCategory | "all",
  showDieline: boolean,
): boolean {
  const category = getElementCategory(element);
  if (categoryFilter === "all") {
    return showDieline || category !== "dieline";
  }
  return category === categoryFilter;
}

export function formatConfidence(confidence: number): string {
  if (!Number.isFinite(confidence)) return "—";
  const clamped = Math.min(1, Math.max(0, confidence));
  return `${Math.round(clamped * 100)}%`;
}

export function formatBBox(bbox: BBox): string {
  const f = (n: number) => (Number.isFinite(n) ? n.toFixed(1) : "—");
  return `(${f(bbox.x0)}, ${f(bbox.y0)}) → (${f(bbox.x1)}, ${f(bbox.y1)}) pt`;
}
