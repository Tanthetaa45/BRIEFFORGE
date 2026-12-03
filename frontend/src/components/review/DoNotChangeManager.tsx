/*
 * WHAT THIS FILE IS FOR
 *   Editor for the Do-Not-Change list: add, rename, edit and delete groups and their items.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by BriefReviewWorkspace; calls POST/PATCH/DELETE /sessions/{id}/do-not-change (lib/api.ts); validation in
 *   lib/review-summary.ts ('Rejected changes' is a reserved group).
 *
 * ON THE FRONTEND
 *   The Do-Not-Change panel under the brief.
 */
"use client";

import {
  Crosshair,
  Lock,
  Pencil,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import {
  isReservedDoNotChangeGroup,
  validateDoNotChangeCreate,
} from "@/lib/review-summary";
import type { ApiError } from "@/lib/api";
import type {
  ArtworkElement,
  DoNotChange,
  DoNotChangeCreateRequest,
  DoNotChangeUpdateRequest,
} from "@/lib/types";

interface DoNotChangeManagerProps {
  groups: DoNotChange[];
  elements: ArtworkElement[];
  isInteractive: boolean;
  mutating: boolean;
  apiError: ApiError | null;
  onAddGroup: (input: DoNotChangeCreateRequest) => Promise<DoNotChange | null>;
  onUpdateGroup: (
    groupName: string,
    input: DoNotChangeUpdateRequest,
  ) => Promise<DoNotChange | null>;
  onDeleteGroup: (groupName: string) => Promise<boolean>;
  onInspectElement: (elementId: string) => void;
}

export function DoNotChangeManager({
  groups,
  elements,
  isInteractive,
  mutating,
  apiError,
  onAddGroup,
  onUpdateGroup,
  onDeleteGroup,
  onInspectElement,
}: DoNotChangeManagerProps) {
  const [showAddForm, setShowAddForm] = useState(false);
  const [newGroupName, setNewGroupName] = useState("");
  const [newGroupNote, setNewGroupNote] = useState("");
  const [newGroupElementIds, setNewGroupElementIds] = useState<string[]>([]);
  const [addSearch, setAddSearch] = useState("");
  const [addValidationError, setAddValidationError] = useState<string | null>(null);

  const [editingGroupName, setEditingGroupName] = useState<string | null>(null);
  const [editNote, setEditNote] = useState("");
  const [editElementIds, setEditElementIds] = useState<string[]>([]);
  const [editSearch, setEditSearch] = useState("");
  const [editValidationError, setEditValidationError] = useState<string | null>(null);

  const [confirmDeleteGroup, setConfirmDeleteGroup] = useState<string | null>(null);

  const knownElementIds = useMemo(() => {
    const set = new Set<string>();
    for (const el of elements) {
      set.add(el.id);
    }
    return set;
  }, [elements]);

  // Map elementId -> group name for fast membership checks.
  const ownerByElementId = useMemo(() => {
    const map = new Map<string, string>();
    for (const group of groups) {
      for (const eid of group.element_ids) {
        map.set(eid, group.group);
      }
    }
    return map;
  }, [groups]);

  const filterElements = (query: string) => {
    const q = query.trim().toLowerCase();
    return elements.filter((el) => {
      if (!q) return true;
      return (
        el.id.toLowerCase().includes(q) ||
        el.text.toLowerCase().includes(q) ||
        el.panel.toLowerCase().includes(q)
      );
    });
  };

  const handleToggleId = (
    id: string,
    setter: (updater: (prev: string[]) => string[]) => void,
  ) => {
    setter((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleCreateSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (mutating) return;

    const validationErr = validateDoNotChangeCreate(newGroupName, newGroupElementIds, groups);
    if (validationErr) {
      setAddValidationError(validationErr);
      return;
    }

    setAddValidationError(null);
    const created = await onAddGroup({
      group: newGroupName.trim(),
      element_ids: newGroupElementIds,
      note: newGroupNote.trim(),
    });
    if (created) {
      setShowAddForm(false);
      setNewGroupName("");
      setNewGroupNote("");
      setNewGroupElementIds([]);
      setAddSearch("");
    }
  };

  const handleStartEdit = (group: DoNotChange) => {
    setConfirmDeleteGroup(null);
    setShowAddForm(false);
    setEditingGroupName(group.group);
    setEditNote(group.note);
    setEditElementIds([...group.element_ids]);
    setEditSearch("");
    setEditValidationError(null);
  };

  const handleSaveEdit = async (groupName: string) => {
    if (mutating) return;
    if (editElementIds.length === 0) {
      setEditValidationError("A protected group must include at least one artwork element.");
      return;
    }

    setEditValidationError(null);
    const updated = await onUpdateGroup(groupName, {
      element_ids: editElementIds,
      note: editNote.trim(),
    });
    if (updated) {
      setEditingGroupName(null);
      setEditNote("");
      setEditElementIds([]);
      setEditSearch("");
    }
  };

  const handleConfirmDelete = async (groupName: string) => {
    if (mutating) return;
    const deleted = await onDeleteGroup(groupName);
    if (deleted) {
      setConfirmDeleteGroup(null);
    }
  };

  return (
    <Card>
      <CardHeader
        title="Do-Not-Change Elements"
        description="Protected artwork groups that the designer must leave untouched."
        badge={
          <Badge tone="neutral">
            <ShieldCheck className="h-3 w-3" />
            {groups.length} groups
          </Badge>
        }
        action={
          isInteractive && !showAddForm ? (
            <Button
              variant="secondary"
              size="sm"
              disabled={mutating}
              icon={<Plus className="h-3.5 w-3.5" />}
              onClick={() => {
                setEditingGroupName(null);
                setConfirmDeleteGroup(null);
                setShowAddForm(true);
              }}
            >
              Add Group
            </Button>
          ) : null
        }
      />

      <div className="space-y-4 p-6">
        {apiError ? (
          <Alert tone="error" title="Could not update Do-Not-Change groups">
            {apiError.message}
          </Alert>
        ) : null}

        {/* Add Custom DNC Group Form */}
        {isInteractive && showAddForm ? (
          <form
            onSubmit={(e) => void handleCreateSubmit(e)}
            noValidate
            className="space-y-3 rounded-xl border border-accent-border bg-surface-secondary p-4"
            aria-label="Create custom Do-Not-Change group"
          >
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs font-semibold text-ink">New Protected Group</p>
              <button
                type="button"
                disabled={mutating}
                onClick={() => setShowAddForm(false)}
                aria-label="Close new group form"
                className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-ink cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            {addValidationError ? (
              <p role="alert" className="text-xs font-medium text-error-text">
                {addValidationError}
              </p>
            ) : null}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor="dnc-new-name" className="text-xs font-medium text-ink">
                  Group Name <span className="text-error-icon">*</span>
                </label>
                <input
                  id="dnc-new-name"
                  type="text"
                  value={newGroupName}
                  disabled={mutating}
                  onChange={(e) => {
                    setNewGroupName(e.target.value);
                    setAddValidationError(null);
                  }}
                  placeholder="e.g. Brand Logo & Legal Marks"
                  className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-1.5 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="dnc-new-note" className="text-xs font-medium text-ink">
                  Protection Note (Optional)
                </label>
                <input
                  id="dnc-new-note"
                  type="text"
                  value={newGroupNote}
                  disabled={mutating}
                  onChange={(e) => setNewGroupNote(e.target.value)}
                  placeholder="Why these elements must stay untouched"
                  className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-1.5 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus"
                />
              </div>
            </div>

            <div className="space-y-1.5 rounded-lg border border-line bg-surface p-3">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-medium text-ink">
                  Select Artwork Elements <span className="text-error-icon">*</span>
                </span>
                <span className="font-mono text-[11px] text-ink-muted">
                  {newGroupElementIds.length} selected
                </span>
              </div>
              <input
                type="search"
                value={addSearch}
                disabled={mutating}
                onChange={(e) => setAddSearch(e.target.value)}
                placeholder="Filter by ID, text, or panel…"
                className="w-full rounded-md border border-line bg-surface-input px-2.5 py-1 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus"
              />
              <div className="max-h-36 space-y-1 overflow-y-auto pr-1">
                {filterElements(addSearch)
                  .slice(0, 50)
                  .map((el) => {
                    const owner = ownerByElementId.get(el.id);
                    const isTaken = Boolean(owner);
                    const checked = newGroupElementIds.includes(el.id);

                    return (
                      <label
                        key={el.id}
                        className={`flex items-center gap-2 rounded px-2 py-1 text-xs ${
                          isTaken
                            ? "cursor-not-allowed opacity-55 text-ink-subtle"
                            : checked
                              ? "cursor-pointer bg-accent-soft text-accent-text"
                              : "cursor-pointer hover:bg-surface-hover text-ink-secondary"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={mutating || isTaken}
                          onChange={() => {
                            handleToggleId(el.id, setNewGroupElementIds);
                            setAddValidationError(null);
                          }}
                          className="h-3.5 w-3.5 rounded border-line-strong accent-accent"
                        />
                        <span className="font-mono text-[11px] font-semibold">{el.id}</span>
                        <span className="truncate flex-1">{el.text.trim() || `[${el.kind}]`}</span>
                        {owner ? (
                          <span className="shrink-0 rounded bg-surface-secondary px-1.5 py-0.5 text-[10px] text-ink-muted">
                            In: {owner}
                          </span>
                        ) : (
                          <span className="shrink-0 font-mono text-[10px] text-ink-subtle">
                            p.{el.page}
                          </span>
                        )}
                      </label>
                    );
                  })}
              </div>
            </div>

            <div className="flex justify-end gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={mutating}
                onClick={() => setShowAddForm(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                size="sm"
                loading={mutating}
                icon={<Plus className="h-3.5 w-3.5" />}
              >
                Create Group
              </Button>
            </div>
          </form>
        ) : null}

        {/* Group Cards */}
        {groups.length === 0 ? (
          <p className="text-xs text-ink-muted">No Do-Not-Change groups recorded.</p>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {groups.map((group) => {
              const isReserved = isReservedDoNotChangeGroup(group.group);
              const isEditing = editingGroupName === group.group;
              const isConfirmingDelete = confirmDeleteGroup === group.group;
              const inspectableIds = group.element_ids.filter((id) => knownElementIds.has(id));

              return (
                <div
                  key={group.group}
                  className={`space-y-2.5 rounded-xl border p-4 ${
                    isReserved
                      ? "border-error-border bg-error-bg/25"
                      : "border-line bg-surface-secondary"
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <p className="text-xs font-semibold text-ink">{group.group}</p>
                        {isReserved ? (
                          <Badge tone="danger">
                            <Lock className="h-2.5 w-2.5" />
                            System · Read-only
                          </Badge>
                        ) : null}
                      </div>
                      <span className="font-mono text-[11px] text-ink-muted">
                        {group.element_ids.length} element
                        {group.element_ids.length === 1 ? "" : "s"}
                      </span>
                    </div>

                    {isInteractive && !isReserved && !isEditing ? (
                      <div className="flex items-center gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={mutating}
                          aria-label={`Edit ${group.group}`}
                          icon={<Pencil className="h-3 w-3" />}
                          onClick={() => handleStartEdit(group)}
                        >
                          Edit
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={mutating}
                          aria-label={`Delete ${group.group}`}
                          icon={<Trash2 className="h-3 w-3 text-error-icon" />}
                          onClick={() => setConfirmDeleteGroup(group.group)}
                        >
                          Delete
                        </Button>
                      </div>
                    ) : null}
                  </div>

                  {isEditing ? (
                    <div className="space-y-2.5 rounded-lg border border-accent-border bg-surface p-3">
                      {editValidationError ? (
                        <p role="alert" className="text-[11px] font-medium text-error-text">
                          {editValidationError}
                        </p>
                      ) : null}

                      <div className="space-y-1">
                        <label
                          htmlFor={`dnc-edit-note-${group.group}`}
                          className="text-[11px] font-medium text-ink"
                        >
                          Note
                        </label>
                        <input
                          id={`dnc-edit-note-${group.group}`}
                          type="text"
                          value={editNote}
                          disabled={mutating}
                          onChange={(e) => setEditNote(e.target.value)}
                          className="w-full rounded-md border border-line-strong bg-surface-input px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus"
                        />
                      </div>

                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="font-medium text-ink">Protected Elements</span>
                          <span className="font-mono text-ink-muted">
                            {editElementIds.length} selected
                          </span>
                        </div>
                        <input
                          type="search"
                          value={editSearch}
                          disabled={mutating}
                          onChange={(e) => setEditSearch(e.target.value)}
                          placeholder="Filter elements…"
                          className="w-full rounded-md border border-line bg-surface-input px-2 py-1 text-xs text-ink placeholder:text-ink-subtle"
                        />
                        <div className="max-h-32 space-y-1 overflow-y-auto pr-1">
                          {filterElements(editSearch)
                            .slice(0, 50)
                            .map((el) => {
                              const owner = ownerByElementId.get(el.id);
                              const ownedByOther = Boolean(owner && owner !== group.group);
                              const checked = editElementIds.includes(el.id);

                              return (
                                <label
                                  key={el.id}
                                  className={`flex items-center gap-2 rounded px-2 py-1 text-xs ${
                                    ownedByOther
                                      ? "cursor-not-allowed opacity-55 text-ink-subtle"
                                      : checked
                                        ? "cursor-pointer bg-accent-soft text-accent-text"
                                        : "cursor-pointer hover:bg-surface-hover text-ink-secondary"
                                  }`}
                                >
                                  <input
                                    type="checkbox"
                                    checked={checked}
                                    disabled={mutating || ownedByOther}
                                    onChange={() => {
                                      handleToggleId(el.id, setEditElementIds);
                                      setEditValidationError(null);
                                    }}
                                    className="h-3.5 w-3.5 rounded border-line-strong accent-accent"
                                  />
                                  <span className="font-mono text-[11px] font-semibold">
                                    {el.id}
                                  </span>
                                  <span className="truncate flex-1">
                                    {el.text.trim() || `[${el.kind}]`}
                                  </span>
                                  {ownedByOther ? (
                                    <span className="shrink-0 text-[10px] text-ink-muted">
                                      In: {owner}
                                    </span>
                                  ) : null}
                                </label>
                              );
                            })}
                        </div>
                      </div>

                      <div className="flex justify-end gap-2 pt-1">
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={mutating}
                          onClick={() => setEditingGroupName(null)}
                        >
                          Cancel
                        </Button>
                        <Button
                          variant="primary"
                          size="sm"
                          loading={mutating}
                          icon={<Save className="h-3 w-3" />}
                          onClick={() => void handleSaveEdit(group.group)}
                        >
                          Save
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <>
                      {group.note ? (
                        <p className="break-words text-[11px] text-ink-muted">{group.note}</p>
                      ) : null}

                      {group.items.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5">
                          {group.items.slice(0, 6).map((item, idx) => (
                            <span
                              key={`${group.group}-${idx}`}
                              className="max-w-full truncate rounded border border-line bg-surface px-2 py-0.5 text-[11px] text-ink-secondary"
                            >
                              {item}
                            </span>
                          ))}
                          {group.items.length > 6 ? (
                            <span className="rounded px-1.5 py-0.5 text-[11px] text-ink-subtle">
                              +{group.items.length - 6} more
                            </span>
                          ) : null}
                        </div>
                      ) : null}

                      {inspectableIds.length > 0 ? (
                        <div className="flex flex-wrap items-center gap-1 pt-1">
                          {inspectableIds.slice(0, 8).map((eid) => (
                            <button
                              key={eid}
                              type="button"
                              onClick={() => onInspectElement(eid)}
                              className="inline-flex items-center gap-1 rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-[10px] font-medium text-accent-text hover:border-accent-border hover:bg-accent-soft cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus"
                            >
                              <Crosshair className="h-2.5 w-2.5" />
                              {eid}
                            </button>
                          ))}
                          {inspectableIds.length > 8 ? (
                            <span className="text-[10px] text-ink-subtle">
                              +{inspectableIds.length - 8} more
                            </span>
                          ) : null}
                        </div>
                      ) : null}
                    </>
                  )}

                  {isInteractive && isConfirmingDelete ? (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-error-border bg-error-bg px-3 py-2 text-[11px] text-error-text">
                      <span>Delete &ldquo;{group.group}&rdquo;?</span>
                      <div className="flex items-center gap-1.5">
                        <Button
                          variant="danger"
                          size="sm"
                          loading={mutating}
                          onClick={() => void handleConfirmDelete(group.group)}
                        >
                          Confirm
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={mutating}
                          onClick={() => setConfirmDeleteGroup(null)}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </Card>
  );
}
