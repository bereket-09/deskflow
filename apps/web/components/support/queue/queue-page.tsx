/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { cn } from "@plane/utils";
import type { TSupportQueue } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { LevelTag } from "../escalation";
import { SlaChip } from "../sla-chips";
import { ChannelTag, EmptyState, PriorityBadge, SelectInput, TierBadge, timeAgo } from "../ui";
import { LogTicketModal } from "./log-ticket-modal";

const QUEUES: { key: TSupportQueue; label: string }[] = [
  { key: "unassigned", label: "Unassigned" },
  { key: "mine", label: "My tickets" },
  { key: "waiting", label: "Waiting on customer" },
  { key: "breach_soon", label: "About to breach" },
  { key: "breached", label: "Breached" },
  { key: "open", label: "All open" },
  { key: "closed", label: "Closed" },
];

export function SupportQueue() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [deskId, setDeskId] = useState<string>("");
  const [queue, setQueue] = useState<TSupportQueue>("unassigned");
  const [customer, setCustomer] = useState("");
  const [priority, setPriority] = useState("");
  const [logOpen, setLogOpen] = useState(false);

  const { data: desks, isLoading: desksLoading } = useSWR(slug ? ["support-desks", slug] : null, () =>
    supportService.listDesks(slug)
  );
  const { data: customers } = useSWR(slug ? ["support-customers", slug] : null, () =>
    supportService.listCustomers(slug, { active: true })
  );

  useEffect(() => {
    if (!deskId && desks?.length) setDeskId(desks[0].id);
  }, [desks, deskId]);

  const { data, isLoading, mutate } = useSWR(
    slug && deskId ? ["support-queue", slug, deskId, queue, customer, priority] : null,
    () =>
      supportService.queue(slug, deskId, queue, { customer: customer || undefined, priority: priority || undefined }),
    { refreshInterval: 30_000 }
  );

  const desk = useMemo(() => desks?.find((d) => d.id === deskId), [desks, deskId]);

  if (!desksLoading && desks && desks.length === 0) {
    return (
      <div className="p-6">
        <EmptyState
          title="No support desk yet"
          body="Turn a project into a support desk to get queues, a client portal and email intake."
          action={
            <Link href={`/${slug}/support/settings/`} className="text-13 font-medium text-accent-primary">
              Set up a desk →
            </Link>
          }
        />
      </div>
    );
  }

  const tickets = data?.results ?? [];

  return (
    <div className="flex h-full flex-col">
      {/* toolbar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-subtle px-5 py-2.5">
        {desks && desks.length > 1 && (
          <SelectInput className="w-44" value={deskId} onChange={(e) => setDeskId(e.target.value)} aria-label="Desk">
            {desks.map((d) => (
              <option key={d.id} value={d.id}>
                {d.display_name || d.project_name}
              </option>
            ))}
          </SelectInput>
        )}
        <div className="flex items-center gap-1">
          {QUEUES.map((q) => {
            const count = (data?.counts as Record<string, number> | undefined)?.[q.key];
            return (
              <button
                key={q.key}
                type="button"
                onClick={() => setQueue(q.key)}
                className={cn(
                  "flex items-center gap-1.5 rounded-md px-2.5 py-1 text-13 font-medium",
                  queue === q.key
                    ? "bg-accent-subtle text-accent-primary"
                    : "text-secondary hover:bg-layer-transparent-hover"
                )}
              >
                {q.label}
                {count !== undefined && (
                  <span className="rounded bg-layer-2 px-1.5 text-11 font-semibold text-secondary">{count}</span>
                )}
              </button>
            );
          })}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <SelectInput
            className="w-44"
            value={customer}
            onChange={(e) => setCustomer(e.target.value)}
            aria-label="Customer"
          >
            <option value="">All customers</option>
            {customers?.results.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </SelectInput>
          <SelectInput
            className="w-32"
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            aria-label="Priority"
          >
            <option value="">Any priority</option>
            <option value="urgent">P1</option>
            <option value="high">P2</option>
            <option value="medium">P3</option>
            <option value="low">P4</option>
          </SelectInput>
          <Button variant="primary" size="md" stretch="auto" label="Log ticket" onClick={() => setLogOpen(true)} />
        </div>
      </div>

      {/* table */}
      <div className="flex-1 overflow-auto">
        <table className="w-full min-w-[1100px] border-collapse text-13">
          <thead className="sticky top-0 z-[1] bg-surface-1">
            <tr className="border-b border-subtle text-left text-12 text-tertiary">
              <th className="w-12 px-5 py-2 font-medium">Pri</th>
              <th className="w-24 py-2 font-medium">Key</th>
              <th className="min-w-72 py-2 font-medium">Title</th>
              <th className="w-52 py-2 font-medium">Customer</th>
              <th className="w-40 py-2 font-medium">Status</th>
              <th className="w-56 py-2 font-medium">SLA</th>
              <th className="w-28 py-2 font-medium">Client active</th>
              <th className="w-24 py-2 pr-5 font-medium">Opened</th>
            </tr>
          </thead>
          <tbody>
            {tickets.map((t) => (
              <tr key={t.id} className="group border-b border-subtle hover:bg-layer-transparent-hover">
                <td className="px-5 py-2.5">
                  <PriorityBadge label={t.priority_label} />
                </td>
                <td className="font-mono py-2.5 text-12 text-tertiary">{t.key}</td>
                <td className="py-2.5 pr-4">
                  <Link href={`/${slug}/browse/${t.key}/`} className="font-medium text-primary group-hover:underline">
                    {t.name}
                  </Link>
                  <div className="mt-0.5 flex items-center gap-2">
                    <ChannelTag channel={t.channel} />
                    <LevelTag level={t.escalation_level} />
                    {t.reporter_email && (
                      <span className="text-11 text-tertiary">{t.reporter_name || t.reporter_email}</span>
                    )}
                  </div>
                </td>
                <td className="py-2.5">
                  {t.customer ? (
                    <Link
                      href={`/${slug}/support/customers/${t.customer}/`}
                      className="flex items-center gap-2 hover:underline"
                    >
                      <span className="truncate text-secondary">{t.customer_name}</span>
                      <TierBadge tier={t.customer_sla_tier} />
                    </Link>
                  ) : (
                    <span className="text-tertiary">Unknown sender</span>
                  )}
                </td>
                <td className="py-2.5 text-secondary">{t.state_name ?? "—"}</td>
                <td className="py-2.5">
                  <div className="flex flex-col items-start gap-1">
                    {t.sla && t.first_response_at === null && <SlaChip label="Reply" clock={t.sla.first_response} />}
                    {t.sla && <SlaChip label="Resolve" clock={t.sla.resolution} />}
                    {!t.sla && (
                      <span className="text-tertiary">
                        {t.first_response_at ? timeAgo(t.first_response_at) : "No reply yet"}
                      </span>
                    )}
                  </div>
                </td>
                <td className="py-2.5 text-secondary">{timeAgo(t.last_customer_activity_at)}</td>
                <td className="py-2.5 pr-5 text-tertiary">{timeAgo(t.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!isLoading && tickets.length === 0 && (
          <div className="p-6">
            <EmptyState
              title={queue === "unassigned" ? "Nothing unassigned" : "No tickets here"}
              body={queue === "mine" ? "Tickets assigned to you will show up here." : undefined}
            />
          </div>
        )}
        {isLoading && <p className="p-6 text-13 text-tertiary">Loading…</p>}
        {data && data.total > tickets.length && (
          <p className="px-5 py-3 text-12 text-tertiary">
            Showing {tickets.length} of {data.total}. Narrow with the filters above.
          </p>
        )}
      </div>

      {desk && (
        <LogTicketModal
          open={logOpen}
          onClose={() => setLogOpen(false)}
          desk={desk}
          onCreated={() => {
            setLogOpen(false);
            void mutate();
          }}
        />
      )}
    </div>
  );
}
