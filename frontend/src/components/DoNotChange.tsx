"use client";

import { useEffect, useRef } from "react";
import type { DoNotChange as DoNotChangeGroup } from "@/lib/types";

interface DoNotChangeProps {
  open: boolean;
  groups: DoNotChangeGroup[];
  onClose: () => void;
  onHighlightElements: (elementIds: string[]) => void;
}

export function DoNotChange({
  open,
  groups,
  onClose,
  onHighlightElements,
}: DoNotChangeProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="dnc-dialog-title"
      onClose={() => onClose()}
      className="ml-auto mr-0 my-0 h-dvh max-h-dvh w-full max-w-xl border-l border-slate-200 bg-white p-0 text-slate-900 shadow-2xl"
    >
      <div className="flex h-full flex-col">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 bg-slate-50">
          <div>
            <h1 id="dnc-dialog-title" className="text-base font-semibold text-slate-900">
              Do-Not-Change List ({groups.length} groups)
            </h1>
            <p className="text-xs text-slate-600 mt-0.5">
              Elements the designer must preserve untouched (including any rejected changes).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            Close
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {groups.length === 0 ? (
            <p className="text-sm text-slate-500">No Do-Not-Change groups available yet.</p>
          ) : (
            groups.map((g) => (
              <div key={g.group} className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-slate-900">{g.group}</h2>
                  {g.element_ids.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        onHighlightElements(g.element_ids);
                        onClose();
                      }}
                      className="text-xs font-medium text-blue-700 hover:underline cursor-pointer"
                    >
                      Show {g.element_ids.length} on artwork
                    </button>
                  )}
                </div>
                {g.note && <p className="text-xs text-slate-600">{g.note}</p>}
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {g.items.slice(0, 14).map((item, idx) => (
                    <span
                      key={`${g.group}-${idx}`}
                      className="rounded bg-white border border-slate-200 px-2 py-0.5 text-[11px] text-slate-700 max-w-full truncate"
                    >
                      {item}
                    </span>
                  ))}
                  {g.items.length > 14 && (
                    <span className="rounded bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                      +{g.items.length - 14} more
                    </span>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </dialog>
  );
}
