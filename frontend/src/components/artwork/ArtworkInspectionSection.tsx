"use client";

import { useMemo, useState } from "react";
import {
  getElementCategory,
  isElementVisibleWithFilter,
} from "@/lib/artwork-coords";
import type { ElementVisualCategory } from "@/lib/artwork-coords";
import type { AnalysisSessionState } from "@/lib/use-analysis-session";
import type { ArtworkElement } from "@/lib/types";
import { ArtworkViewer } from "./ArtworkViewer";
import { ElementInspector } from "./ElementInspector";

interface ArtworkInspectionSectionProps {
  session: AnalysisSessionState;
  onRefreshElements: () => void;
}

export function ArtworkInspectionSection({
  session,
  onRefreshElements,
}: ArtworkInspectionSectionProps) {
  const [requestedPage, setRequestedPage] = useState(1);
  const [selectedElementId, setSelectedElementId] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<ElementVisualCategory | "all">("all");
  const [showDieline, setShowDieline] = useState(false);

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
  };

  const handleSelectFromList = (element: ArtworkElement) => {
    setSelectedElementId(element.id);
    if (element.page >= 1 && (pageCount === 0 || element.page <= pageCount)) {
      setRequestedPage(element.page);
    }
  };

  const handleToggleDieline = () => {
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
    if (selectedElement.page >= 1 && (pageCount === 0 || selectedElement.page <= pageCount)) {
      setRequestedPage(selectedElement.page);
    }
  };

  const extractionCompleted =
    session.completedStages.includes("extract") || session.elementsHydrated;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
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
          categoryFilter={categoryFilter}
          showDieline={showDieline}
          elementsHydrated={session.elementsHydrated}
          elementsLoading={session.elementsLoading}
          onSelectElement={handleSelectFromList}
          onCategoryFilterChange={setCategoryFilter}
          onToggleDieline={handleToggleDieline}
          onRevealSelectedElement={handleRevealSelectedElement}
          onRefreshElements={onRefreshElements}
        />
      </div>
    </div>
  );
}
