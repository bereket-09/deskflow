/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { supportService } from "@/services/support.service";
import type { TIncident } from "@/services/support.service";
import { EmptyState, Field, Modal, SelectInput, TextArea, TextInput, errorText, timeAgo } from "../ui";

function NewIncident({
  slug,
  deskId,
  onClose,
  onCreated,
}: {
  slug: string;
  deskId: string;
  onClose: () => void;
  onCreated: (i: TIncident) => void;
}) {
  const [title, setTitle] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const { data } = useSWR(["incident-open", slug, deskId], () => supportService.queue(slug, deskId, "open"));
  const save = async () => {
    try {
      onCreated(await supportService.createIncident(slug, { desk: deskId, title, tickets: picked }));
      onClose();
    } catch (err) {
      setToast({ type: "error", title: "Could not create the incident", message: errorText(err) });
    }
  };
  return (
    <Modal
      open
      wide
      title="New major incident"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Create"
            disabled={!title.trim()}
            onClick={() => void save()}
          />
        </>
      }
    >
      <Field label="Title">
        <TextInput
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="SMS delivery outage"
          // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
          autoFocus
        />
      </Field>
      <div>
        <p className="mb-1 text-12 font-medium text-secondary">Link open tickets ({picked.length})</p>
        <ul className="max-h-60 divide-y divide-subtle overflow-y-auto rounded-md border border-subtle">
          {data?.results.map((t) => (
            <li key={t.id}>
              <label className="flex cursor-pointer items-center gap-2 px-2 py-1.5 text-13">
                <input
                  type="checkbox"
                  checked={picked.includes(t.id)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, t.id] : picked.filter((p) => p !== t.id))}
                />
                <span className="font-mono w-20 text-12 text-tertiary">{t.key}</span>
                <span className="min-w-0 flex-1 truncate text-primary">{t.name}</span>
              </label>
            </li>
          ))}
          {data && data.results.length === 0 && <li className="px-2 py-3 text-13 text-tertiary">No open tickets.</li>}
        </ul>
      </div>
    </Modal>
  );
}

function IncidentDetail({
  slug,
  id,
  deskId,
  onChanged,
}: {
  slug: string;
  id: string;
  deskId: string;
  onChanged: () => void;
}) {
  const { data, mutate } = useSWR(["incident", slug, id], () => supportService.getIncident(slug, id));
  const { data: open } = useSWR(["incident-open", slug, deskId], () => supportService.queue(slug, deskId, "open"));
  const [body, setBody] = useState("");
  const [add, setAdd] = useState("");
  if (!data) return <p className="p-4 text-13 text-tertiary">Loading…</p>;
  const linked = new Set(data.tickets?.map((t) => t.id));
  const run = async (fn: () => Promise<unknown>, fail: string) => {
    try {
      await fn();
      await mutate();
      onChanged();
    } catch (err) {
      setToast({ type: "error", title: fail, message: errorText(err) });
    }
  };
  return (
    <div className="flex flex-col gap-5 p-4">
      <div className="flex items-center gap-3">
        <h2 className="min-w-0 flex-1 truncate text-16 font-semibold text-primary">{data.title}</h2>
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          label={data.is_resolved ? "Reopen" : "Mark resolved"}
          onClick={() =>
            void run(
              () => supportService.updateIncident(slug, id, { is_resolved: !data.is_resolved }),
              "Could not update"
            )
          }
        />
      </div>
      <section>
        <h3 className="mb-1 text-13 font-semibold text-primary">Post an update to all linked tickets</h3>
        <TextArea
          value={body}
          onChange={(e) => setBody(e.target.value)}
          placeholder="Carrier is rerouting traffic, next update in 30 minutes"
        />
        <div className="mt-2 flex items-center gap-2">
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label={`Post to ${data.tickets?.filter(Boolean).length ?? 0} tickets`}
            disabled={!body.trim()}
            onClick={() =>
              void run(async () => {
                const r = await supportService.postIncidentUpdate(slug, id, body);
                setBody("");
                setToast({ type: "success", title: `Update sent to ${r.ticket_count} open tickets` });
              }, "Could not post the update")
            }
          />
          <span className="text-12 text-tertiary">Closed tickets are skipped. Customers see it as a public reply.</span>
        </div>
      </section>
      <section>
        <h3 className="mb-1 text-13 font-semibold text-primary">Linked tickets</h3>
        <ul className="divide-y divide-subtle">
          {data.tickets?.map((t) => (
            <li key={t.id} className="flex items-center gap-3 py-1.5 text-13">
              <span className="font-mono w-20 text-12 text-tertiary">{t.key}</span>
              <span className="min-w-0 flex-1 truncate text-primary">{t.name}</span>
              <span className="w-32 truncate text-secondary">{t.customer_name ?? "—"}</span>
              <button
                type="button"
                className="text-12 text-tertiary hover:text-primary"
                onClick={() =>
                  void run(
                    () => supportService.updateIncident(slug, id, { remove_tickets: [t.id] }),
                    "Could not unlink"
                  )
                }
              >
                Unlink
              </button>
            </li>
          ))}
        </ul>
        <div className="mt-2 flex items-center gap-2">
          <SelectInput className="w-72" value={add} onChange={(e) => setAdd(e.target.value)} aria-label="Add ticket">
            <option value="">Add a ticket…</option>
            {open?.results
              .filter((t) => !linked.has(t.id))
              .map((t) => (
                <option key={t.id} value={t.id}>
                  {t.key} {t.name}
                </option>
              ))}
          </SelectInput>
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            label="Link"
            disabled={!add}
            onClick={() =>
              void run(async () => {
                await supportService.updateIncident(slug, id, { add_tickets: [add] });
                setAdd("");
              }, "Could not link")
            }
          />
        </div>
      </section>
      <section>
        <h3 className="mb-1 text-13 font-semibold text-primary">Updates</h3>
        {data.updates?.length === 0 && <p className="text-13 text-tertiary">None yet.</p>}
        {data.updates?.map((u) => (
          <p key={u.id} className="py-1 text-13 text-secondary">
            <span className="font-medium text-primary">{u.author}</span> · {timeAgo(u.created_at)} · sent to{" "}
            {u.ticket_count} · {u.body}
          </p>
        ))}
      </section>
    </div>
  );
}

export function IncidentsPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data: desks } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));
  const { data: incidents, mutate } = useSWR(slug ? ["incidents", slug] : null, () =>
    supportService.listIncidents(slug)
  );
  const [selected, setSelected] = useState("");
  const [creating, setCreating] = useState(false);
  const desk = desks?.[0];
  const current = incidents?.find((i) => i.id === selected);
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 p-6">
      <div className="flex items-center gap-3">
        <h1 className="text-18 font-semibold text-primary">Major incidents</h1>
        <div className="ml-auto">
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="New incident"
            disabled={!desk}
            onClick={() => setCreating(true)}
          />
        </div>
      </div>
      {incidents?.length === 0 && (
        <EmptyState
          title="No incidents"
          body="Create one when many customers report the same problem, then update them all at once."
        />
      )}
      <div className="grid grid-cols-[18rem_1fr] gap-4">
        <ul className="divide-y divide-subtle self-start">
          {incidents?.map((i) => (
            <li key={i.id}>
              <button
                type="button"
                onClick={() => setSelected(i.id)}
                className={cn(
                  "flex w-full flex-col items-start gap-0.5 px-2 py-2 text-left",
                  selected === i.id ? "bg-layer-2" : "hover:bg-layer-transparent-hover"
                )}
              >
                <span className="w-full truncate text-13 font-medium text-primary">{i.title}</span>
                <span className="text-12 text-tertiary">
                  {i.is_resolved ? "Resolved" : "Ongoing"} · {i.ticket_count} tickets · {timeAgo(i.created_at)}
                </span>
              </button>
            </li>
          ))}
        </ul>
        {current && desk && (
          <IncidentDetail
            key={current.id}
            slug={slug}
            id={current.id}
            deskId={current.desk}
            onChanged={() => void mutate()}
          />
        )}
      </div>
      {creating && desk && (
        <NewIncident
          slug={slug}
          deskId={desk.id}
          onClose={() => setCreating(false)}
          onCreated={(i) => {
            void mutate();
            setSelected(i.id);
          }}
        />
      )}
    </div>
  );
}
