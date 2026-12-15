/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import type { THandoverTicket, TAgentAvailability } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { LevelTag } from "../escalation";
import { EmptyState, SelectInput, TextArea, errorText, timeAgo } from "../ui";

function Section({ title, rows, slug }: { title: string; rows: THandoverTicket[]; slug: string }) {
  return (
    <section>
      <h2 className="mb-1 text-14 font-semibold text-primary">
        {title} <span className="font-normal text-tertiary">{rows.length}</span>
      </h2>
      {rows.length === 0 ? (
        <p className="text-13 text-tertiary">None.</p>
      ) : (
        <ul className="divide-y divide-subtle">
          {rows.map((t) => (
            <li key={t.id} className="flex items-center gap-3 py-1.5 text-13">
              <span className="w-8 text-12 font-semibold text-secondary">{t.priority_label}</span>
              <Link href={`/${slug}/browse/${t.key}/`} className="font-mono w-24 text-12 text-tertiary hover:underline">
                {t.key}
              </Link>
              <span className="min-w-0 flex-1 truncate text-primary">{t.name}</span>
              <LevelTag level={t.escalation_level} />
              <span className="w-36 truncate text-secondary">{t.customer_name ?? "—"}</span>
              <span className="w-32 truncate text-secondary">{t.assignees.join(", ") || "Unassigned"}</span>
              <span className="w-24 text-tertiary">{t.state_name}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const STATUS_LABEL = { available: "Available", busy: "Busy", offline: "Offline" } as const;

export function HandoverReport() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [deskId, setDeskId] = useState("");
  const [note, setNote] = useState("");
  const { data: desks } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));
  useEffect(() => {
    if (!deskId && desks?.length) setDeskId(desks[0].id);
  }, [desks, deskId]);
  const { data, mutate } = useSWR(slug && deskId ? ["support-handover", slug, deskId] : null, () =>
    supportService.handover(slug, deskId)
  );
  const { data: agents, mutate: mutateAgents } = useSWR(slug ? ["support-availability", slug] : null, () =>
    supportService.availability(slug)
  );
  const setStatus = async (agent: TAgentAvailability, status: TAgentAvailability["status"]) => {
    try {
      await supportService.setAvailability(slug, { user: agent.user, status });
      void mutateAgents();
    } catch (err) {
      setToast({ type: "error", title: "Could not change status", message: errorText(err) });
    }
  };
  const addNote = async () => {
    try {
      await supportService.addHandoverNote(slug, deskId, note);
      setNote("");
      void mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not save note", message: errorText(err) });
    }
  };

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 p-6 print:max-w-none print:p-0">
      <div className="flex items-center gap-3">
        <h1 className="text-18 font-semibold text-primary">Shift handover</h1>
        {desks && desks.length > 1 && (
          <SelectInput
            className="w-48 print:hidden"
            value={deskId}
            onChange={(e) => setDeskId(e.target.value)}
            aria-label="Desk"
          >
            {desks.map((d) => (
              <option key={d.id} value={d.id}>
                {d.display_name || d.project_name}
              </option>
            ))}
          </SelectInput>
        )}
        <div className="ml-auto print:hidden">
          <Button variant="secondary" size="md" stretch="auto" label="Print" onClick={() => window.print()} />
        </div>
      </div>
      {!data && deskId && <p className="text-13 text-tertiary">Loading…</p>}
      {desks?.length === 0 && <EmptyState title="No support desk yet" />}
      {data && (
        <>
          <Section title="Open P1 and P2" rows={data.p1_p2_open} slug={slug} />
          <Section title="Breached" rows={data.breached} slug={slug} />
          <Section title="About to breach" rows={data.about_to_breach} slug={slug} />
          <Section title="Unassigned" rows={data.unassigned} slug={slug} />
          <Section title="Waiting on customer for over two days" rows={data.waiting_over_two_days} slug={slug} />
          <section>
            <h2 className="mb-1 text-14 font-semibold text-primary">Notes from the last 24 hours</h2>
            {data.notes.map((n) => (
              <p key={n.id} className="py-1 text-13 text-secondary">
                <span className="font-medium text-primary">{n.author}</span> · {timeAgo(n.created_at)} · {n.body}
              </p>
            ))}
            <div className="mt-2 flex items-start gap-2 print:hidden">
              <TextArea
                className="min-h-16"
                placeholder="Leave a note for the next shift"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                label="Add note"
                disabled={!note.trim()}
                onClick={() => void addNote()}
              />
            </div>
          </section>
        </>
      )}
      <section className="print:hidden">
        <h2 className="mb-1 text-14 font-semibold text-primary">Agent availability</h2>
        <p className="mb-2 text-12 text-tertiary">Only available agents receive auto-assigned tickets.</p>
        <ul className="divide-y divide-subtle">
          {agents?.map((a) => (
            <li key={a.user} className="flex items-center gap-3 py-1.5 text-13">
              <span className="flex-1 text-primary">{a.name}</span>
              <SelectInput
                className="w-36"
                value={a.status}
                onChange={(e) => void setStatus(a, e.target.value as TAgentAvailability["status"])}
              >
                {Object.entries(STATUS_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </SelectInput>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
