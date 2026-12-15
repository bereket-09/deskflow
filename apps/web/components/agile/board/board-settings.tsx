/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import {
  draggable,
  dropTargetForElements,
  monitorForElements,
} from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { DeleteOutline, DragDropOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import type { TBoardColumn, TBoardState, TCardField, TEstimation, TSwimlane } from "@/services/board.service";
import { CARD_FIELDS, boardService } from "@/services/board.service";
import { errorText } from "../utils";

const COLUMN_DRAG = "board-settings-column";
const inputClass =
  "rounded-md border border-subtle-1 bg-surface-1 px-2 py-1 text-body-sm-regular text-primary outline-none focus:border-accent-strong";
const labelClass = "mb-1 block text-caption-md-medium text-secondary";
const HIDDEN = "";

type Draft = {
  columns: TBoardColumn[];
  swimlane: TSwimlane;
  estimation: TEstimation;
  card_fields: TCardField[];
};

type Props = {
  workspaceSlug: string;
  projectId: string;
  isOpen: boolean;
  onClose: () => void;
  onSaved: () => void;
  initial: Draft;
  states: TBoardState[];
};

function newId() {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const parseLimit = (raw: string): number | null => {
  if (raw.trim() === "") return null;
  const value = Number(raw);
  return Number.isInteger(value) && value >= 0 ? value : null;
};

function ColumnRow(props: {
  column: TBoardColumn;
  index: number;
  onChange: (patch: Partial<TBoardColumn>) => void;
  onDelete: () => void;
  canDelete: boolean;
}) {
  const { column, index, onChange, onDelete, canDelete } = props;
  const ref = useRef<HTMLDivElement>(null);
  const handleRef = useRef<HTMLButtonElement>(null);
  const [edge, setEdge] = useState<"before" | "after" | null>(null);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    return combine(
      draggable({
        element,
        dragHandle: handleRef.current ?? undefined,
        getInitialData: () => ({ type: COLUMN_DRAG, columnId: column.id }),
        onDragStart: () => setDragging(true),
        onDrop: () => setDragging(false),
      }),
      dropTargetForElements({
        element,
        canDrop: ({ source }) => source.data.type === COLUMN_DRAG && source.data.columnId !== column.id,
        getData: () => ({ columnId: column.id }),
        onDrag: ({ location }) => {
          const rect = element.getBoundingClientRect();
          setEdge(location.current.input.clientY < rect.top + rect.height / 2 ? "before" : "after");
        },
        onDragLeave: () => setEdge(null),
        onDrop: () => setEdge(null),
      })
    );
  }, [column.id]);

  return (
    <div
      ref={ref}
      className={cn(
        "relative flex items-center gap-2 rounded-md border border-subtle bg-surface-1 p-2",
        dragging && "opacity-40"
      )}
    >
      {edge && (
        <span
          className={cn(
            "pointer-events-none absolute right-0 left-0 h-0.5 bg-accent-primary",
            edge === "before" ? "-top-1.5" : "-bottom-1.5"
          )}
        />
      )}
      <button
        ref={handleRef}
        type="button"
        aria-label={`Drag ${column.name} to reorder`}
        className="cursor-grab text-tertiary hover:text-primary"
      >
        <DragDropOutline className="size-4" />
      </button>
      <input
        className={cn(inputClass, "min-w-0 flex-1")}
        value={column.name}
        maxLength={60}
        aria-label={`Column ${index + 1} name`}
        onChange={(e) => onChange({ name: e.target.value })}
      />
      <label className="flex items-center gap-1 text-caption-md-regular text-tertiary">
        Min
        <input
          className={cn(inputClass, "w-14")}
          inputMode="numeric"
          value={column.min ?? ""}
          aria-label={`${column.name} minimum`}
          onChange={(e) => onChange({ min: parseLimit(e.target.value) })}
        />
      </label>
      <label className="flex items-center gap-1 text-caption-md-regular text-tertiary">
        Max
        <input
          className={cn(inputClass, "w-14")}
          inputMode="numeric"
          value={column.max ?? ""}
          aria-label={`${column.name} maximum`}
          onChange={(e) => onChange({ max: parseLimit(e.target.value) })}
        />
      </label>
      <button
        type="button"
        disabled={!canDelete}
        aria-label={`Delete ${column.name}`}
        title={canDelete ? "Delete column" : "A board needs at least one column"}
        onClick={onDelete}
        className="text-tertiary hover:text-[#dc2626] disabled:opacity-40"
      >
        <DeleteOutline className="size-4" />
      </button>
    </div>
  );
}

export function BoardSettings(props: Props) {
  const { workspaceSlug, projectId, isOpen, onClose, onSaved, initial, states } = props;
  const [draft, setDraft] = useState<Draft>(initial);
  const [saving, setSaving] = useState(false);
  const draftRef = useRef(draft);
  draftRef.current = draft;

  useEffect(() => {
    if (isOpen) setDraft(initial);
    // only reset when the dialog opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    return monitorForElements({
      canMonitor: ({ source }) => source.data.type === COLUMN_DRAG,
      onDrop: ({ source, location }) => {
        const target = location.current.dropTargets[0];
        if (!target) return;
        const from = source.data.columnId as string;
        const to = target.data.columnId as string;
        const rect = target.element.getBoundingClientRect();
        const after = location.current.input.clientY >= rect.top + rect.height / 2;
        setDraft((prev) => {
          const moving = prev.columns.find((c) => c.id === from);
          if (!moving) return prev;
          const rest = prev.columns.filter((c) => c.id !== from);
          const at = rest.findIndex((c) => c.id === to);
          rest.splice(at + (after ? 1 : 0), 0, moving);
          return { ...prev, columns: rest };
        });
      },
    });
  }, [isOpen]);

  const columnOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const col of draft.columns) for (const id of col.state_ids) map.set(id, col.id);
    return map;
  }, [draft.columns]);

  const patchColumn = (id: string, patch: Partial<TBoardColumn>) =>
    setDraft((prev) => ({
      ...prev,
      columns: prev.columns.map((c) => (c.id === id ? { ...c, ...patch } : c)),
    }));

  const assign = (stateId: string, columnId: string) =>
    setDraft((prev) => ({
      ...prev,
      columns: prev.columns.map((c) => {
        const without = c.state_ids.filter((s) => s !== stateId);
        return c.id === columnId ? { ...c, state_ids: [...without, stateId] } : { ...c, state_ids: without };
      }),
    }));

  const invalid =
    draft.columns.some((c) => !c.name.trim()) ||
    draft.columns.some((c) => c.min !== null && c.max !== null && c.min > c.max);

  const toggleField = (key: TCardField) =>
    setDraft((prev) => ({
      ...prev,
      card_fields: prev.card_fields.includes(key)
        ? prev.card_fields.filter((f) => f !== key)
        : [...prev.card_fields, key],
    }));

  const save = async () => {
    setSaving(true);
    try {
      await boardService.saveConfig(workspaceSlug, projectId, {
        columns: draft.columns.map((c) => ({ ...c, name: c.name.trim() })),
        swimlane: draft.swimlane,
        estimation: draft.estimation,
        card_fields: draft.card_fields,
      });
      onSaved();
      onClose();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't save the board settings",
        message: errorText(err, "Please try again."),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={isOpen} disablePointerDismissal onOpenChange={(next) => !next && onClose()}>
      <DialogContent size="lg">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>Board settings</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody>
            <div className="space-y-5">
              <section>
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="text-body-sm-semibold text-primary">Columns</h3>
                  <Button
                    variant="secondary"
                    size="sm"
                    stretch="auto"
                    label="Add column"
                    disabled={draft.columns.length >= 12}
                    onClick={() =>
                      setDraft((prev) => ({
                        ...prev,
                        columns: [
                          ...prev.columns,
                          {
                            id: newId(),
                            name: "New column",
                            state_ids: [],
                            min: null,
                            max: null,
                          },
                        ],
                      }))
                    }
                  />
                </div>
                <div className="space-y-2">
                  {draft.columns.map((column, index) => (
                    <ColumnRow
                      key={column.id}
                      column={column}
                      index={index}
                      canDelete={draft.columns.length > 1}
                      onChange={(patch) => patchColumn(column.id, patch)}
                      onDelete={() =>
                        setDraft((prev) => ({
                          ...prev,
                          columns: prev.columns.filter((c) => c.id !== column.id),
                        }))
                      }
                    />
                  ))}
                </div>
                {invalid && (
                  <p className="mt-2 text-caption-md-regular text-[#dc2626]">
                    Every column needs a name, and a minimum can't be above its maximum.
                  </p>
                )}
              </section>

              <section>
                <h3 className="mb-1 text-body-sm-semibold text-primary">Statuses</h3>
                <p className="mb-2 text-caption-md-regular text-tertiary">
                  Choose the column each status appears in. Work items in a hidden status are not shown on the board.
                  Dropping a card on a column moves it to the first of its statuses.
                </p>
                <div className="grid grid-cols-1 gap-x-4 gap-y-1.5 sm:grid-cols-2">
                  {states.map((state) => (
                    <label key={state.id} className="flex items-center gap-2">
                      <span className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: state.color }} />
                      <span className="min-w-0 flex-1 truncate text-body-sm-regular text-primary">{state.name}</span>
                      <select
                        className={cn(inputClass, "w-36")}
                        aria-label={`Column for ${state.name}`}
                        value={columnOf.get(state.id) ?? HIDDEN}
                        onChange={(e) => assign(state.id, e.target.value)}
                      >
                        <option value={HIDDEN}>Hidden</option>
                        {draft.columns.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name || "Unnamed"}
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                </div>
              </section>

              <section className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className={labelClass} htmlFor="board-default-lane">
                    Default swimlanes
                  </label>
                  <select
                    id="board-default-lane"
                    className={cn(inputClass, "w-full")}
                    value={draft.swimlane}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        swimlane: e.target.value as TSwimlane,
                      })
                    }
                  >
                    <option value="none">None</option>
                    <option value="assignee">Assignee</option>
                    <option value="epic">Epic</option>
                    <option value="parent">Parent (group sub-tasks)</option>
                  </select>
                </div>
                <div>
                  <label className={labelClass} htmlFor="board-estimation">
                    Column totals
                  </label>
                  <select
                    id="board-estimation"
                    className={cn(inputClass, "w-full")}
                    value={draft.estimation}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        estimation: e.target.value as TEstimation,
                      })
                    }
                  >
                    <option value="points">Story points</option>
                    <option value="count">Work item count</option>
                    <option value="time">Original time estimate</option>
                  </select>
                </div>
              </section>

              <section>
                <h3 className="mb-2 text-body-sm-semibold text-primary">Card fields</h3>
                <div className="flex flex-wrap gap-x-4 gap-y-1.5">
                  {CARD_FIELDS.map((field) => (
                    <label key={field.key} className="flex items-center gap-1.5 text-body-sm-regular text-secondary">
                      <input
                        type="checkbox"
                        className="size-3.5 accent-[var(--color-accent-primary,#3f76ff)]"
                        checked={draft.card_fields.includes(field.key)}
                        onChange={() => toggleField(field.key)}
                      />
                      {field.label}
                    </label>
                  ))}
                </div>
              </section>
            </div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Save"
            loading={saving}
            disabled={invalid}
            onClick={() => void save()}
          />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
}
