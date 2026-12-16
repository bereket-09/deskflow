/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import {
  draggable,
  dropTargetForElements,
  monitorForElements,
} from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { setToast } from "@plane/blocks/toast";
import { PriorityIcon } from "@plane/blocks/icons";
import { EIssuesStoreType } from "@plane/types";
import { cn } from "@plane/utils";
import useSWR from "swr";
import { StatusLozenge } from "@/components/common/status-lozenge";
import { IssuePeekOverview } from "@/components/issues/peek-overview";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { agileService } from "@/services/agile.service";
import type { TBacklogItem, TListSection, TSectionsPayload } from "@/services/agile.service";
import { errorText } from "./utils";

const ITEM = "section-item";
const BOX = "section-box";
const NONE = "none";

type Edge = "before" | "after";

function Row({
  item,
  sectionId,
  canEdit,
  onOpen,
}: {
  item: TBacklogItem;
  sectionId: string;
  canEdit: boolean;
  onOpen: (id: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [edge, setEdge] = useState<Edge | null>(null);
  const [dragging, setDragging] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || !canEdit) return;
    const edgeOf = (y: number): Edge => {
      const r = el.getBoundingClientRect();
      return y < r.top + r.height / 2 ? "before" : "after";
    };
    return combine(
      draggable({
        element: el,
        getInitialData: () => ({ type: ITEM, itemId: item.id }),
        onDragStart: () => setDragging(true),
        onDrop: () => setDragging(false),
      }),
      dropTargetForElements({
        element: el,
        canDrop: ({ source }) => source.data.type === ITEM && source.data.itemId !== item.id,
        getData: ({ input }) => ({ kind: "row", sectionId, itemId: item.id, edge: edgeOf(input.clientY) }),
        onDrag: ({ location, self }) =>
          setEdge(
            location.current.dropTargets[0]?.element === self.element ? edgeOf(location.current.input.clientY) : null
          ),
        onDragLeave: () => setEdge(null),
        onDrop: () => setEdge(null),
      })
    );
  }, [canEdit, item.id, sectionId]);
  return (
    // oxlint-disable-next-line jsx_a11y/click-events-have-key-events -- keyboard open is handled by the list's data-kb-row navigation
    <div
      ref={ref}
      role="row"
      data-kb-row
      onClick={() => onOpen(item.id)}
      className={cn(
        "relative flex h-10 cursor-pointer items-center gap-3 border-b border-subtle px-3 text-body-sm-regular last:border-b-0 hover:bg-layer-1",
        dragging && "opacity-40"
      )}
    >
      {edge && (
        <span
          className={cn(
            "pointer-events-none absolute right-0 left-0 z-10 h-0.5 bg-accent-primary",
            edge === "before" ? "-top-px" : "-bottom-px"
          )}
        />
      )}
      <PriorityIcon priority={item.priority as never} />
      <span className="w-20 shrink-0 text-tertiary">
        {item.project_identifier}-{item.sequence_id}
      </span>
      <span className="min-w-0 flex-1 truncate text-primary">{item.name}</span>
      {item.state.name && <StatusLozenge name={item.state.name} group={item.state.group} />}
    </div>
  );
}

function Box(props: {
  id: string;
  name: string;
  items: TBacklogItem[];
  canEdit: boolean;
  sortable: boolean;
  empty: string;
  onOpen: (id: string) => void;
  onRename?: (name: string) => void;
  onDelete?: () => void;
}) {
  const { id, name, items, canEdit, sortable, empty, onOpen, onRename, onDelete } = props;
  const ref = useRef<HTMLDivElement>(null);
  const handleRef = useRef<HTMLSpanElement>(null);
  const [over, setOver] = useState(false);
  const [edge, setEdge] = useState<Edge | null>(null);
  const [open, setOpen] = useState(true);
  const [editing, setEditing] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || !canEdit) return;
    const parts = [
      dropTargetForElements({
        element: el,
        canDrop: ({ source }) =>
          source.data.type === ITEM || (sortable && source.data.type === BOX && source.data.sectionId !== id),
        getData: ({ input }) => {
          const r = el.getBoundingClientRect();
          return { kind: "box", sectionId: id, edge: input.clientY < r.top + r.height / 2 ? "before" : "after" };
        },
        onDragEnter: () => setOver(true),
        onDragLeave: () => {
          setOver(false);
          setEdge(null);
        },
        onDrop: () => {
          setOver(false);
          setEdge(null);
        },
        onDrag: ({ source, location }) => {
          if (source.data.type !== BOX) return;
          const r = el.getBoundingClientRect();
          setEdge(location.current.input.clientY < r.top + r.height / 2 ? "before" : "after");
        },
      }),
    ];
    if (sortable && handleRef.current) {
      parts.push(
        draggable({ element: el, dragHandle: handleRef.current, getInitialData: () => ({ type: BOX, sectionId: id }) })
      );
    }
    return combine(...parts);
  }, [canEdit, id, sortable]);
  return (
    <div
      ref={ref}
      className={cn(
        "relative rounded-lg border border-subtle bg-surface-1",
        over && "border-accent-strong bg-accent-subtle/30"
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
      <div className="group/box flex items-center gap-2 px-3 py-2">
        {sortable && canEdit && (
          <span
            ref={handleRef}
            className="cursor-grab text-tertiary select-none"
            title="Drag to reorder"
            aria-label="Drag section"
          >
            ⋮⋮
          </span>
        )}
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="text-tertiary"
          aria-label={open ? "Collapse" : "Expand"}
        >
          {open ? "▾" : "▸"}
        </button>
        {editing ? (
          <input
            // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (inline editor)
            autoFocus
            defaultValue={name}
            className="rounded border border-subtle px-1.5 py-0.5 text-body-sm-medium text-primary"
            onBlur={(e) => {
              setEditing(false);
              if (e.target.value.trim() && e.target.value.trim() !== name) onRename?.(e.target.value.trim());
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.currentTarget.blur();
              if (e.key === "Escape") setEditing(false);
            }}
          />
        ) : (
          <span
            className={cn("text-body-sm-medium text-primary", onRename && canEdit && "cursor-text")}
            onDoubleClick={() => onRename && canEdit && setEditing(true)}
          >
            {name}
          </span>
        )}
        <span className="text-body-xs-regular text-tertiary">({items.length})</span>
        <span className="flex-1" />
        {onDelete && canEdit && (
          <button
            type="button"
            onClick={onDelete}
            className="text-body-xs-regular text-tertiary opacity-0 group-hover/box:opacity-100 hover:text-primary"
          >
            Delete section
          </button>
        )}
      </div>
      {open && (
        <div className="border-t border-subtle">
          {items.length === 0 ? (
            <p className="px-3 py-4 text-body-xs-regular text-tertiary">{empty}</p>
          ) : (
            items.map((it) => <Row key={it.id} item={it} sectionId={id} canEdit={canEdit} onOpen={onOpen} />)
          )}
        </div>
      )}
    </div>
  );
}

/** Jira-style custom sections: named boxes of work items, independent of status or sprint. */
export function SectionsRoot({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const key = ["list-sections", workspaceSlug, projectId];
  const { data, mutate, isLoading } = useSWR<TSectionsPayload>(
    key,
    () => agileService.sections(workspaceSlug, projectId),
    {
      revalidateOnFocus: false,
    }
  );
  const { peekIssue, setPeekIssue } = useIssueDetail();
  const [name, setName] = useState("");
  // refresh statuses and titles after the side panel closes (edits there change them)
  const peekOpen = Boolean(peekIssue);
  const wasPeekOpen = useRef(false);
  useEffect(() => {
    if (wasPeekOpen.current && !peekOpen) void mutate();
    wasPeekOpen.current = peekOpen;
  }, [peekOpen, mutate]);
  const canEdit = true; // the API rejects guests and non-members; the UI is only reachable by members
  const open = useCallback(
    (id: string) => setPeekIssue({ workspaceSlug, projectId, issueId: id }),
    [projectId, setPeekIssue, workspaceSlug]
  );
  const fail = (title: string, err: unknown) =>
    setToast({ type: "error", title, message: errorText(err, "Please try again.") });

  // Optimistic: apply the change at once, send it, roll back with a toast if it fails.
  const optimistic = useCallback(
    async (apply: (d: TSectionsPayload) => TSectionsPayload, send: () => Promise<unknown>, title: string) => {
      try {
        await mutate(
          async (current) => {
            await send();
            return current ? apply(current) : current;
          },
          {
            optimisticData: (current) => (current ? apply(current) : (current as never)),
            rollbackOnError: true,
            revalidate: true,
          }
        );
      } catch (err) {
        fail(title, err);
      }
    },
    [mutate]
  );

  const dataRef = useRef(data);
  dataRef.current = data;

  useEffect(
    () =>
      monitorForElements({
        onDrop: ({ source, location }) => {
          const target = location.current.dropTargets[0];
          const current = dataRef.current;
          if (!target || !current) return;
          const t = target.data as { kind: string; sectionId: string; itemId?: string; edge?: Edge };
          if (source.data.type === BOX) {
            const moving = source.data.sectionId as string;
            if (t.sectionId === moving || t.sectionId === NONE) return;
            const order = current.sections.map((s) => s.id).filter((i) => i !== moving);
            const idx = order.indexOf(t.sectionId);
            const at = t.edge === "before" ? idx : idx + 1;
            const body = t.edge === "before" ? { before_id: t.sectionId } : { after_id: t.sectionId };
            void optimistic(
              (d) => {
                const m = d.sections.find((s) => s.id === moving);
                if (!m) return d;
                const rest = d.sections.filter((s) => s.id !== moving);
                rest.splice(at, 0, m);
                return { ...d, sections: rest };
              },
              () => agileService.updateSection(workspaceSlug, projectId, moving, body),
              "Couldn't move the section"
            );
            return;
          }
          const itemId = source.data.itemId as string;
          if (itemId === t.itemId) return;
          const all = [...current.sections.flatMap((s) => s.items), ...current.unsectioned];
          const item = all.find((i) => i.id === itemId);
          if (!item) return;
          const body = {
            issue_ids: [itemId],
            to: t.sectionId,
            ...(t.itemId ? (t.edge === "before" ? { before_id: t.itemId } : { after_id: t.itemId }) : {}),
          };
          void optimistic(
            (d) => {
              const strip = (items: TBacklogItem[]) => items.filter((i) => i.id !== itemId);
              const place = (items: TBacklogItem[]) => {
                const next = strip(items);
                const at = t.itemId ? next.findIndex((i) => i.id === t.itemId) : next.length;
                next.splice(t.itemId && t.edge === "after" ? at + 1 : Math.max(at, 0), 0, item);
                return next;
              };
              return {
                ...d,
                sections: d.sections.map((s) => ({
                  ...s,
                  items: s.id === t.sectionId ? place(s.items) : strip(s.items),
                })),
                unsectioned: t.sectionId === NONE ? place(d.unsectioned) : strip(d.unsectioned),
              };
            },
            () => agileService.moveToSection(workspaceSlug, projectId, body),
            "Couldn't move the work item"
          );
        },
      }),
    [optimistic, projectId, workspaceSlug]
  );

  const create = async () => {
    const n = name.trim();
    if (!n) return;
    try {
      await agileService.createSection(workspaceSlug, projectId, n);
      setName("");
      await mutate();
    } catch (err) {
      fail("Couldn't create the section", err);
    }
  };

  const sections: TListSection[] = data?.sections ?? [];
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-3 p-4">
      <p className="text-body-xs-regular text-tertiary">
        Sections are boxes you name yourself, independent of status or sprint. Drag work items between them, or drag a
        section by its handle to reorder.
      </p>
      {isLoading && <p className="text-body-sm-regular text-tertiary">Loading...</p>}
      {sections.map((s) => (
        <Box
          key={s.id}
          id={s.id}
          name={s.name}
          items={s.items}
          canEdit={canEdit}
          sortable
          empty="Drop work items here."
          onOpen={open}
          onRename={(n) =>
            void optimistic(
              (d) => ({ ...d, sections: d.sections.map((x) => (x.id === s.id ? { ...x, name: n } : x)) }),
              () => agileService.updateSection(workspaceSlug, projectId, s.id, { name: n }),
              "Couldn't rename the section"
            )
          }
          onDelete={() =>
            void optimistic(
              (d) => ({
                ...d,
                sections: d.sections.filter((x) => x.id !== s.id),
                unsectioned: [...d.unsectioned, ...s.items],
              }),
              () => agileService.deleteSection(workspaceSlug, projectId, s.id),
              "Couldn't delete the section"
            )
          }
        />
      ))}
      {data && (
        <Box
          id={NONE}
          name="Not in a section"
          items={data.unsectioned}
          canEdit={canEdit}
          sortable={false}
          empty="Every open work item is in a section."
          onOpen={open}
        />
      )}
      {canEdit && (
        <div className="flex items-center gap-2">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && void create()}
            placeholder="New section name"
            className="w-64 rounded-md border border-subtle bg-surface-1 px-2.5 py-1.5 text-body-sm-regular text-primary"
          />
          <button
            type="button"
            onClick={() => void create()}
            disabled={!name.trim()}
            className="rounded-md bg-accent-primary px-3 py-1.5 text-body-sm-medium text-on-color disabled:opacity-50"
          >
            Create section
          </button>
        </div>
      )}
      <IssuePeekOverview storeType={EIssuesStoreType.PROJECT} />
    </div>
  );
}
