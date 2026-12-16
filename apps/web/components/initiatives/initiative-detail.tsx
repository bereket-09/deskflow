/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { Link, useNavigate } from "react-router";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { StatusLozenge } from "@/components/common/status-lozenge";
import { Modal, TextInput, errorText } from "@/components/support/ui";
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";
import { useConfirm } from "@/hooks/use-confirm";
import { initiativesService } from "@/services/initiatives.service";
import { InitiativeModal } from "./initiative-modal";
import { InitiativeStatus, PersonAvatar, ProgressBar, fmtDate } from "./common";

type Picker = "epic" | "project" | null;

/** Modal list to pick an epic or a project not yet linked. */
const LinkPicker = observer(function LinkPicker({
  workspaceSlug,
  kind,
  linked,
  onPick,
  onClose,
}: {
  workspaceSlug: string;
  kind: "epic" | "project";
  linked: Set<string>;
  onPick: (id: string) => Promise<void>;
  onClose: () => void;
}) {
  const { workspaceProjectIds, getProjectById } = useProject();
  const [query, setQuery] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const { data: epics } = useSWR(
    kind === "epic" ? ["initiative-epic-options", workspaceSlug, query] : null,
    () => initiativesService.epicOptions(workspaceSlug, query),
    { keepPreviousData: true }
  );
  const q = query.trim().toLowerCase();
  const options =
    kind === "epic"
      ? (epics ?? []).map((e) => ({ id: e.id, label: e.name, hint: e.key }))
      : (workspaceProjectIds ?? [])
          .map((id) => getProjectById(id))
          .filter((p) => p && (!q || p.name.toLowerCase().includes(q) || p.identifier.toLowerCase().includes(q)))
          .map((p) => ({ id: p!.id, label: p!.name, hint: p!.identifier }));
  const pick = async (id: string) => {
    setBusyId(id);
    try {
      await onPick(id);
      onClose();
    } catch (err) {
      setToast({ type: "error", title: "Could not add", message: errorText(err) });
    } finally {
      setBusyId(null);
    }
  };
  return (
    <Modal open title={kind === "epic" ? "Add epic" : "Add project"} onClose={onClose}>
      <TextInput
        // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
        autoFocus
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder={kind === "epic" ? "Search epics by name or project key" : "Search projects"}
      />
      <ul className="-mx-2 max-h-72 overflow-y-auto">
        {options.map((o) => (
          <li key={o.id}>
            <button
              type="button"
              disabled={linked.has(o.id) || busyId !== null}
              onClick={() => pick(o.id)}
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-13 text-primary hover:bg-layer-1 disabled:opacity-50"
            >
              <span className="w-16 shrink-0 text-12 text-tertiary">{o.hint}</span>
              <span className="min-w-0 flex-1 truncate">{o.label}</span>
              {linked.has(o.id) && <span className="text-12 text-tertiary">Added</span>}
            </button>
          </li>
        ))}
        {options.length === 0 && <li className="px-2 py-2 text-13 text-tertiary">Nothing to add.</li>}
      </ul>
    </Modal>
  );
});

const COLS = "grid-cols-[minmax(0,1fr)_9rem_12rem_2rem]";

export const InitiativeDetailPage = observer(function InitiativeDetailPage({
  workspaceSlug,
  initiativeId,
}: {
  workspaceSlug: string;
  initiativeId: string;
}) {
  const navigate = useNavigate();
  const { allowPermissions } = useUserPermissions();
  const canEdit = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.WORKSPACE,
    workspaceSlug
  );
  const [picker, setPicker] = useState<Picker>(null);
  const [editing, setEditing] = useState(false);
  const { confirm, dialog: confirmDialog } = useConfirm();
  const { data, error, mutate } = useSWR(
    ["initiative", workspaceSlug, initiativeId],
    () => initiativesService.detail(workspaceSlug, initiativeId),
    { revalidateOnFocus: false }
  );

  if (error) return <p className="px-8 py-6 text-13 text-tertiary">Initiative not found.</p>;
  if (!data) return <p className="px-8 py-6 text-13 text-tertiary">Loading…</p>;

  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await mutate();
    } catch (err) {
      setToast({ type: "error", title: "Something went wrong", message: errorText(err) });
    }
  };
  const remove = async () => {
    const ok = await confirm({
      title: `Delete the initiative "${data.name}"?`,
      content: "Linked epics and projects are not affected.",
    });
    if (!ok) return;
    await run(async () => {
      await initiativesService.remove(workspaceSlug, initiativeId);
      navigate(`/${workspaceSlug}/initiatives/`);
    });
  };

  return (
    <div className="h-full overflow-y-auto px-8 py-6">
      {confirmDialog}
      <Link to={`/${workspaceSlug}/initiatives/`} className="text-12 text-tertiary hover:text-secondary">
        ← Initiatives
      </Link>
      <div className="mt-2 flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="truncate text-h4-semibold text-primary">{data.name}</h1>
          {data.description && (
            <p className="mt-1 max-w-3xl text-13 whitespace-pre-wrap text-secondary">{data.description}</p>
          )}
        </div>
        {canEdit && (
          <div className="flex shrink-0 gap-2">
            <Button variant="secondary" size="md" stretch="auto" label="Edit" onClick={() => setEditing(true)} />
            <Button variant="secondary" size="md" stretch="auto" label="Delete" onClick={remove} />
          </div>
        )}
      </div>
      <div className="mt-4 flex max-w-3xl flex-wrap items-center gap-x-8 gap-y-3">
        <InitiativeStatus status={data.status} />
        <PersonAvatar person={data.lead_detail} />
        <span className="text-12 text-secondary tabular-nums">
          {fmtDate(data.start_date)} – {fmtDate(data.target_date)}
        </span>
        <div className="w-60">
          <ProgressBar progress={data.progress} />
        </div>
        <span className="text-12 text-tertiary">
          {data.progress.done} of {data.progress.total} work items done · {data.progress.by_group.started} in progress ·{" "}
          {data.progress.by_group.backlog + data.progress.by_group.unstarted} to do
        </span>
      </div>

      <Section
        title="Epics"
        action={
          canEdit && (
            <Button variant="secondary" size="sm" stretch="auto" label="Add epic" onClick={() => setPicker("epic")} />
          )
        }
        empty={data.epics.length === 0 ? "No epics linked yet." : null}
      >
        {data.epics.map((e) => (
          <Row
            key={e.id}
            to={`/${workspaceSlug}/browse/${e.key}/`}
            title={e.name}
            hint={`${e.key} · ${e.project_name}`}
            side={e.state ? <StatusLozenge name={e.state.name} group={e.state.group} /> : <span />}
            progress={e.progress}
            onRemove={
              canEdit ? () => run(() => initiativesService.removeEpic(workspaceSlug, initiativeId, e.id)) : undefined
            }
          />
        ))}
      </Section>

      <Section
        title="Projects"
        action={
          canEdit && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Add project"
              onClick={() => setPicker("project")}
            />
          )
        }
        empty={data.projects.length === 0 ? "No projects linked yet." : null}
      >
        {data.projects.map((p) => (
          <Row
            key={p.id}
            to={`/${workspaceSlug}/projects/${p.id}/issues/`}
            title={p.name}
            hint={p.identifier}
            side={<span />}
            progress={p.progress}
            onRemove={
              canEdit ? () => run(() => initiativesService.removeProject(workspaceSlug, initiativeId, p.id)) : undefined
            }
          />
        ))}
      </Section>

      {picker && (
        <LinkPicker
          workspaceSlug={workspaceSlug}
          kind={picker}
          linked={new Set(picker === "epic" ? data.epics.map((e) => e.id) : data.projects.map((p) => p.id))}
          onPick={async (id) => {
            await (picker === "epic"
              ? initiativesService.addEpic(workspaceSlug, initiativeId, id)
              : initiativesService.addProject(workspaceSlug, initiativeId, id));
            await mutate();
          }}
          onClose={() => setPicker(null)}
        />
      )}
      {editing && (
        <InitiativeModal
          workspaceSlug={workspaceSlug}
          open
          initiative={data}
          onClose={() => setEditing(false)}
          onSaved={() => void mutate()}
        />
      )}
    </div>
  );
});

function Section({
  title,
  action,
  empty,
  children,
}: {
  title: string;
  action: React.ReactNode;
  empty: string | null;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-8 max-w-5xl">
      <div className="flex items-center justify-between border-b border-subtle pb-2">
        <h2 className="text-13 font-semibold text-primary">{title}</h2>
        {action}
      </div>
      {empty ? <p className="px-1 py-3 text-13 text-tertiary">{empty}</p> : children}
    </section>
  );
}

function Row({
  to,
  title,
  hint,
  side,
  progress,
  onRemove,
}: {
  to: string;
  title: string;
  hint: string;
  side: React.ReactNode;
  progress: React.ComponentProps<typeof ProgressBar>["progress"];
  onRemove?: () => void;
}) {
  return (
    <div className={`grid ${COLS} items-center gap-4 border-b border-subtle px-1 py-2.5 hover:bg-layer-1`}>
      <Link to={to} className="min-w-0">
        <div className="truncate text-13 font-medium text-primary hover:underline">{title}</div>
        <div className="truncate text-12 text-tertiary">{hint}</div>
      </Link>
      {side}
      <ProgressBar progress={progress} />
      {onRemove ? (
        <button
          type="button"
          onClick={onRemove}
          aria-label="Remove"
          title="Remove from initiative"
          className="text-tertiary hover:text-primary"
        >
          ×
        </button>
      ) : (
        <span />
      )}
    </div>
  );
}
