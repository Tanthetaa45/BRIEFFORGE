/*
 * WHAT THIS FILE IS FOR
 *   Review-screen helpers: progress counts (accepted/edited/rejected/pending), row-edit, manual-row and
 *   Do-Not-Change validation, the reserved 'Rejected changes' group.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by BriefReviewWorkspace, ManualRowForm and DoNotChangeManager.
 *
 * ON THE FRONTEND
 *   The progress bar and the validation messages in the review screen.
 */
import type { BriefRow, DoNotChange, ManualRowRequest } from "./types";

export const RESERVED_DNC_GROUP = "Rejected changes";

export function isReservedDoNotChangeGroup(groupName: string): boolean {
  return groupName.trim().toLowerCase() === RESERVED_DNC_GROUP.toLowerCase();
}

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

export interface ManualRowValidation {
  valid: boolean;
  payload: ManualRowRequest | null;
  errors: Partial<Record<"element" | "current_value" | "new_value" | "location" | "reason", string>>;
}

export function validateManualRowInput(input: {
  element: string;
  current_value: string;
  new_value: string;
  location: string;
  reason: string;
  theme: string;
  element_ids: string[];
}): ManualRowValidation {
  const errors: ManualRowValidation["errors"] = {};

  const element = input.element.trim();
  const current_value = input.current_value.trim();
  const new_value = input.new_value.trim();
  const location = input.location.trim();
  const reason = input.reason.trim();

  if (!element) errors.element = "Element description is required.";
  if (!current_value) errors.current_value = "Current value is required.";
  if (!new_value) errors.new_value = "Proposed new value is required.";
  if (!location) errors.location = "Artwork location is required.";
  if (!reason) errors.reason = "Reason is required.";

  if (Object.keys(errors).length > 0) {
    return { valid: false, payload: null, errors };
  }

  return {
    valid: true,
    payload: {
      element,
      current_value,
      new_value,
      location,
      reason,
      theme: input.theme.trim() || "other",
      element_ids: Array.from(new Set(input.element_ids)),
    },
    errors: {},
  };
}

export function validateDoNotChangeCreate(
  groupName: string,
  elementIds: string[],
  existingGroups: DoNotChange[],
): string | null {
  const trimmed = groupName.trim();
  if (!trimmed) {
    return "Group name is required.";
  }
  if (isReservedDoNotChangeGroup(trimmed)) {
    return `"${RESERVED_DNC_GROUP}" is reserved for rejected brief rows.`;
  }
  if (existingGroups.some((g) => g.group.toLowerCase() === trimmed.toLowerCase())) {
    return `A Do-Not-Change group named "${trimmed}" already exists.`;
  }
  if (elementIds.length === 0) {
    return "Select at least one extracted artwork element to protect.";
  }
  return null;
}
