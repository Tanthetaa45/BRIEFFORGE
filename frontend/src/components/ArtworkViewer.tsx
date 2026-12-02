"use client";

import { useMemo, useState } from "react";
import { getPageImageUrl } from "@/lib/api";
import type { ArtworkElement, BriefRow, Conflict, DoNotChange, PageSize } from "@/lib/types";

interface ArtworkViewerProps {
  sessionId: string;
  elements: ArtworkElement[];
  pageSizes: PageSize[];
  rows?: BriefRow[];
  conflicts?: Conflict[];
  doNotChange?: DoNotChange[];
  selectedElementIds?: string[];
  onSelectElement?: (elementId: string) => void;
}

type HighlightColour = "green" | "blue" | "purple" | "red" | "grey";

const COLOUR_STYLES: Record<HighlightColour, { border: string; bg: string; badge: string; label: string }> = {
  green: {
    border: "border-emerald-600",
    bg: "bg-emerald-500/15",
    badge: "bg-emerald-600 text-white",
    label: "Requested",
  },
  blue: {
    border: "border-blue-600",
    bg: "bg-blue-500/15",
    badge: "bg-blue-600 text-white",
    label: "Implied",
  },
  purple: {
    border: "border-purple-600",
    bg: "bg-purple-500/15",
    badge: "bg-purple-600 text-white",
    label: "AI-suggested",
  },
  red: {
    border: "border-red-600",
    bg: "bg-red-500/15",
    badge: "bg-red-600 text-white",
    label: "Conflict",
  },
  grey: {
    border: "border-slate-500",
    bg: "bg-slate-400/10",
    badge: "bg-slate-600 text-white",
    label: "Do not change",
  },
};

export function ArtworkViewer({
  sessionId,
  elements,
  pageSizes,
  rows = [],
  conflicts = [],
  doNotChange = [],
  selectedElementIds = [],
  onSelectElement,
}: ArtworkViewerProps) {
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [dragOrigin, setDragOrigin] = useState({ x: 0, y: 0 });
  const [inspectedId, setInspectedId] = useState<string | null>(null);

  const pageSize = pageSizes[page - 1] ?? pageSizes[0] ?? { width: 1292, height: 1081 };
  const pageElements = useMemo(
    () => elements.filter((el) => el.page === page && el.kind !== "dieline"),
    [elements, page],
  );

  // Map each element ID to its highest-priority highlight colour + badge labels.
  const highlightMap = useMemo(() => {
    const map = new Map<string, { colour: HighlightColour; labels: string[] }>();

    for (const group of doNotChange) {
      if (group.group.toLowerCase().includes("dieline")) continue;
      for (const eid of group.element_ids) {
        if (!map.has(eid)) {
          map.set(eid, { colour: "grey", labels: [] });
        }
      }
    }

    for (const c of conflicts) {
      for (const eid of c.element_ids) {
        const entry = map.get(eid);
        map.set(eid, {
          colour: "red",
          labels: [...(entry?.labels ?? []), c.id],
        });
      }
    }

    for (const row of rows) {
      if (row.status === "rejected") continue;
      const colour: HighlightColour =
        row.origin === "requested"
          ? "green"
          : row.origin === "ai_suggested"
            ? "purple"
            : row.source.toLowerCase().includes("conflict")
              ? "red"
              : "blue";
      for (const eid of row.element_ids) {
        const existing = map.get(eid);
        const nextColour = existing?.colour === "red" ? "red" : colour;
        map.set(eid, {
          colour: nextColour,
          labels: [...(existing?.labels ?? []), row.id],
        });
      }
    }

    return map;
  }, [rows, conflicts, doNotChange]);

  const activeId = selectedElementIds[0] ?? inspectedId;
  const activeElement = elements.find((el) => el.id === activeId) ?? null;

  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm flex flex-col overflow-hidden">
      {/* Toolbar */}
      <div className="border-b border-slate-200 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-slate-900">Artwork Viewer</span>
          {pageSizes.length > 1 && (
            <div className="flex items-center gap-1 text-xs">
              {pageSizes.map((_, i) => (
                <button
                  key={i + 1}
                  type="button"
                  onClick={() => setPage(i + 1)}
                  className={`rounded px-2 py-1 font-medium cursor-pointer ${
                    page === i + 1
                      ? "bg-slate-900 text-white"
                      : "bg-white border border-slate-300 text-slate-700"
                  }`}
                >
                  P{i + 1}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.25).toFixed(2))))}
            aria-label="Zoom out"
            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            −
          </button>
          <span className="text-xs font-mono text-slate-600 w-12 text-center">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(3, Number((z + 0.25).toFixed(2))))}
            aria-label="Zoom in"
            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
            }}
            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            Reset
          </button>
        </div>
      </div>

      {/* Legend */}
      <div className="border-b border-slate-200 px-4 py-2 flex flex-wrap items-center gap-3 text-xs text-slate-600 bg-white">
        {(Object.keys(COLOUR_STYLES) as HighlightColour[]).map((key) => (
          <span key={key} className="inline-flex items-center gap-1.5">
            <span className={`inline-block h-2.5 w-2.5 rounded-sm border ${COLOUR_STYLES[key].border} ${COLOUR_STYLES[key].bg}`} />
            {COLOUR_STYLES[key].label}
          </span>
        ))}
      </div>

      {/* Pan/Zoom Viewport */}
      <div
        className="relative overflow-hidden bg-slate-100 select-none cursor-grab active:cursor-grabbing min-h-[360px] flex items-center justify-center p-3"
        onPointerDown={(ev) => {
          if ((ev.target as HTMLElement).closest("button")) return;
          setDragging(true);
          setDragOrigin({ x: ev.clientX - pan.x, y: ev.clientY - pan.y });
        }}
        onPointerMove={(ev) => {
          if (!dragging) return;
          setPan({ x: ev.clientX - dragOrigin.x, y: ev.clientY - dragOrigin.y });
        }}
        onPointerUp={() => setDragging(false)}
        onPointerLeave={() => setDragging(false)}
      >
        <div
          className="relative shadow-md bg-white origin-center transition-transform duration-75"
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={getPageImageUrl(sessionId, page, 150)}
            alt={`Artwork page ${page}`}
            draggable={false}
            className="block max-w-full h-auto"
          />

          {/* Overlay bounding boxes scaled directly via pageSize pt -> % */}
          <div className="absolute inset-0">
            {pageElements.map((el) => {
              const info = highlightMap.get(el.id);
              const isSelected = selectedElementIds.includes(el.id) || inspectedId === el.id;
              if (!info && !isSelected) return null;

              const left = `${(el.bbox.x0 / pageSize.width) * 100}%`;
              const top = `${(el.bbox.y0 / pageSize.height) * 100}%`;
              const width = `${((el.bbox.x1 - el.bbox.x0) / pageSize.width) * 100}%`;
              const height = `${((el.bbox.y1 - el.bbox.y0) / pageSize.height) * 100}%`;
              const style = COLOUR_STYLES[info?.colour ?? "blue"];

              return (
                <button
                  key={el.id}
                  type="button"
                  title={`${el.id} (${el.panel}): ${el.text}`}
                  onClick={() => {
                    setInspectedId(el.id);
                    onSelectElement?.(el.id);
                  }}
                  style={{ left, top, width, height }}
                  className={`absolute border-2 rounded-xs transition-all cursor-pointer ${style.border} ${style.bg} ${
                    isSelected ? "ring-2 ring-amber-400 ring-offset-1 z-20" : "z-10 hover:z-20"
                  }`}
                >
                  {info && info.labels.length > 0 && (
                    <span
                      className={`absolute -top-4 left-0 rounded px-1 py-0.5 font-mono text-[9px] font-bold leading-none shadow-xs ${style.badge}`}
                    >
                      {info.labels.slice(0, 2).join(",")}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Selected Element Footer */}
      <div className="border-t border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-700 min-h-[42px] flex items-center justify-between gap-3">
        {activeElement ? (
          <>
            <div className="truncate">
              <span className="font-mono font-semibold text-slate-900 mr-2">
                {activeElement.id}
              </span>
              <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[11px] font-medium text-slate-700 mr-2">
                {activeElement.panel}
              </span>
              <span className="text-slate-700">{activeElement.text}</span>
            </div>
          </>
        ) : (
          <span className="text-slate-500">
            Click any highlighted element on the artwork or any row in the brief to inspect it.
          </span>
        )}
      </div>
    </div>
  );
}
