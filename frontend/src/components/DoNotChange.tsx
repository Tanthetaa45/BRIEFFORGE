"use client";

import { useEffect, useRef } from "react";
import { MapPin, ShieldCheck, X } from "lucide-react";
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
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 bg-[#0b132b] text-white">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-emerald-400" aria-hidden="true" />
            <div>
              <h1 id="dnc-dialog-title" className="text-base font-semibold text-white">
                Do-Not-Change Locklist ({groups.length} groups)
              </h1>
              <p className="text-xs text-slate-300 mt-0.5">
                Elements the designer must preserve untouched (including rejected rows).
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Do-Not-Change list"
            className="inline-flex items-center gap-1 rounded-lg bg-white/10 px-3 py-1.5 text-xs font-medium text-white hover:bg-white/20 cursor-pointer"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
            Close
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4 bg-slate-50">
          {groups.length === 0 ? (
            <p className="text-sm text-slate-500">No Do-Not-Change groups available yet.</p>
          ) : (
            groups.map((g) => (
              <div key={g.group} className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-slate-900">{g.group}</h2>
                  {g.element_ids.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        onHighlightElements(g.element_ids);
                        onClose();
                      }}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#0057a3] hover:underline cursor-pointer"
                    >
                      <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                      Show {g.element_ids.length} on artwork
                    </button>
                  )}
                </div>
                {g.note && <p className="text-xs text-slate-600 prose-pretty">{g.note}</p>}
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {g.items.slice(0, 14).map((item, idx) => (
                    <span
                      key={`${g.group}-${idx}`}
                      className="rounded-md bg-slate-50 border border-slate-200 px-2 py-0.5 text-[11px] text-slate-700 max-w-full truncate"
                    >
                      {item}
                    </span>
                  ))}
                  {g.items.length > 14 && (
                    <span className="rounded-md bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700">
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
