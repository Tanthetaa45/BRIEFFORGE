import type { BriefRow } from "./types";

export interface ReviewProgress {
  total: number;
  pending: number;
  accepted: number;
  edited: number;
  rejected: number;
  deferred: number;
  /** Number of rows with any non-pending decision (accepted, edited, rejected, or deferred). */
  decided: number;
  /** Matches backend finalize rule: at least one row exists and zero rows remain pending. */
  isReadyForFinalization: boolean;
}

export function computeReviewProgress(rows: BriefRow[]): ReviewProgress {
  let pending = 0;
  let accepted = 0;
  let edited = 0;
  let rejected = 0;
  let deferred = 0;

  for (const row of rows) {
    switch (row.status) {
      case "pending":
        pending += 1;
        break;
      case "accepted":
        accepted += 1;
        break;
      case "edited":
        edited += 1;
        break;
      case "rejected":
        rejected += 1;
        break;
      case "deferred":
        deferred += 1;
        break;
    }
  }

  const total = rows.length;
  const decided = total - pending;

  return {
    total,
    pending,
    accepted,
    edited,
    rejected,
    deferred,
    decided,
    isReadyForFinalization: total > 0 && pending === 0,
  };
}

export interface RowEditValidation {
  valid: boolean;
  trimmed: string;
  error: string | null;
}

/**
 * Validate an edited `new_value` before sending PATCH /sessions/{id}/rows/{row_id}.
 * Matches backend `graph.decide_row`: edited rows require a non-empty trimmed string.
 */
export function validateRowEditValue(value: string): RowEditValidation {
  const trimmed = value.trim();
  if (!trimmed) {
    return {
      valid: false,
      trimmed: "",
      error: "Proposed new value cannot be empty.",
    };
  }
  return {
    valid: true,
    trimmed,
    error: null,
  };
}
