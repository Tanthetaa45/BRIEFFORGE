/*
 * WHAT THIS FILE IS FOR
 *   Container that pairs the artwork viewer with the element inspector and keeps their selection in sync.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Rendered by the session page; exposes a handle so brief rows can jump to an element (focus + highlight).
 *
 * ON THE FRONTEND
 *   The artwork panel: the page image on one side, the extracted element list on the other.
 */
"use client";

import { forwardRef, useImperativeHandle, useMemo, useRef, useState } from "react";
import {
  getElementCategory,
  isElementVisibleWithFilter,
} from "@/lib/artwork-coords";
import type { ElementVisualCategory } from "@/lib/artwork-coords";
import type { AnalysisSessionState } from "@/lib/use-analysis-session";
import type { ArtworkElement } from "@/lib/types";
import { ArtworkViewer } from "./ArtworkViewer";
import { ElementInspector } from "./ElementInspector";

export interface ArtworkInspectionHandle {
  /** Select an element, jump to its page, reveal it if filtered out, and scroll into view. */
  focusElement: (elementId: string) => void;
}

interface ArtworkInspectionSectionProps {
  session: AnalysisSessionState;
  onRefreshElements: () => void;
}

export const ArtworkInspectionSection = forwardRef<
  ArtworkInspectionHandle,
  ArtworkInspectionSectionProps
>(function ArtworkInspectionSection({ session, onRefreshElements }, ref) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [requestedPage, setRequestedPage] = useState(1);
  const [selectedElementId, setSelectedElementId] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<ElementVisualCategory | "all">("all");
  const [showDieline, setShowDieline] = useState(false);
  const [filterRevealNotice, setFilterRevealNotice] = useState<string | null>(null);

  // Backend guarantees `page_sizes` has one entry per PDF page (0-based array for 1-based pages).
  const pageCount = session.pageSizes.length;
  const currentPage = pageCount > 0 ? Math.min(Math.max(1, requestedPage), pageCount) : 1;
  const currentPageSize = pageCount > 0 ? session.pageSizes[currentPage - 1] : undefined;

  const filteredElements = useMemo(
    () =>
      session.elements.filter((el) =>
        isElementVisibleWithFilter(el, categoryFilter, showDieline),
      ),
    [session.elements, categoryFilter, showDieline],
  );

  const visibleElementsOnPage = useMemo(
    () => filteredElements.filter((el) => el.page === currentPage),
    [filteredElements, currentPage],
  );

  const selectedElement = useMemo(
    () =>
      selectedElementId
        ? (session.elements.find((el) => el.id === selectedElementId) ?? null)
        : null,
    [session.elements, selectedElementId],
  );

  const selectedIsHiddenByFilter = useMemo(
    () =>
      selectedElement !== null &&
      !isElementVisibleWithFilter(selectedElement, categoryFilter, showDieline),
    [selectedElement, categoryFilter, showDieline],
  );

  const handleSelectOverlay = (elementId: string) => {
    setSelectedElementId(elementId);
    setFilterRevealNotice(null);
  };

  const handleSelectFromList = (element: ArtworkElement) => {
    setSelectedElementId(element.id);
    setFilterRevealNotice(null);
    if (element.page >= 1 && (pageCount === 0 || element.page <= pageCount)) {
      setRequestedPage(element.page);
    }
  };

  const handleCategoryFilterChange = (next: ElementVisualCategory | "all") => {
    setCategoryFilter(next);
    setFilterRevealNotice(null);
  };

  const handleToggleDieline = () => {
    setFilterRevealNotice(null);
    if (categoryFilter === "dieline") {
      setCategoryFilter("all");
      setShowDieline(false);
    } else {
      setShowDieline((prev) => !prev);
    }
  };

  const handleRevealSelectedElement = () => {
    if (!selectedElement) return;
    const category = getElementCategory(selectedElement);
    setCategoryFilter("all");
    if (category === "dieline") {
      setShowDieline(true);
    }
    setFilterRevealNotice(null);
    if (selectedElement.page >= 1 && (pageCount === 0 || selectedElement.page <= pageCount)) {
      setRequestedPage(selectedElement.page);
    }
  };

  useImperativeHandle(
    ref,
    () => ({
      focusElement: (elementId: string) => {
        const target = session.elements.find((el) => el.id === elementId);
        if (!target) return;

        setSelectedElementId(target.id);
        if (target.page >= 1 && (pageCount === 0 || target.page <= pageCount)) {
          setRequestedPage(target.page);
        }

        if (!isElementVisibleWithFilter(target, categoryFilter, showDieline)) {
          const category = getElementCategory(target);
          setCategoryFilter("all");
          if (category === "dieline") {
            setShowDieline(true);
          }
          setFilterRevealNotice(
            `Cleared active filter to highlight ${target.id} on page ${target.page}.`,
          );
        } else {
          setFilterRevealNotice(null);
        }

        containerRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      },
    }),
    [session.elements, pageCount, categoryFilter, showDieline],
  );

  const extractionCompleted =
    session.completedStages.includes("extract") || session.elementsHydrated;

  return (
    <div ref={containerRef} className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      <div className="lg:col-span-8">
        <ArtworkViewer
          sessionId={session.sessionId}
          pageNumber={currentPage}
          pageCount={pageCount}
          pageSize={currentPageSize}
          visibleElements={visibleElementsOnPage}
          selectedElementId={selectedElement?.id ?? null}
          extractionCompleted={extractionCompleted}
          elementsLoading={session.elementsLoading}
          onPageChange={setRequestedPage}
          onSelectElement={handleSelectOverlay}
        />
      </div>

      <div className="lg:col-span-4">
        <ElementInspector
          allElements={session.elements}
          filteredElements={filteredElements}
          selectedElement={selectedElement}
          selectedIsHiddenByFilter={selectedIsHiddenByFilter}
          filterRevealNotice={filterRevealNotice}
          categoryFilter={categoryFilter}
          showDieline={showDieline}
          elementsHydrated={session.elementsHydrated}
          elementsLoading={session.elementsLoading}
          onSelectElement={handleSelectFromList}
          onCategoryFilterChange={handleCategoryFilterChange}
          onToggleDieline={handleToggleDieline}
          onRevealSelectedElement={handleRevealSelectedElement}
          onDismissRevealNotice={() => setFilterRevealNotice(null)}
          onRefreshElements={onRefreshElements}
        />
      </div>
    </div>
  );
});
