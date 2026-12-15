/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { supportService } from "@/services/support.service";
import type { TCsatGroup } from "@/services/support.service";
import { EmptyState, SelectInput, timeAgo } from "../ui";

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-12 text-tertiary">{label}</p>
      <p className="text-20 font-semibold text-primary">{value}</p>
    </div>
  );
}

function Group({ title, rows }: { title: string; rows: TCsatGroup[] }) {
  return (
    <section>
      <h2 className="mb-1 text-14 font-semibold text-primary">{title}</h2>
      {rows.length === 0 ? (
        <p className="text-13 text-tertiary">No answers yet.</p>
      ) : (
        <ul className="divide-y divide-subtle">
          {rows.map((r) => (
            <li key={r.name} className="flex items-center gap-3 py-1.5 text-13">
              <span className="min-w-0 flex-1 truncate text-primary">{r.name}</span>
              <span className="w-24 text-secondary">{r.responses} answers</span>
              <span className="w-16 font-medium text-primary">{r.average?.toFixed(2)}</span>
              <span className="w-20 text-secondary">{r.satisfied_percent}% happy</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function CsatPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [days, setDays] = useState(30);
  const { data } = useSWR(slug ? ["csat", slug, days] : null, () => supportService.csat(slug, { days }));
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 p-6">
      <div className="flex items-center gap-3">
        <h1 className="text-18 font-semibold text-primary">Customer satisfaction</h1>
        <SelectInput
          className="ml-auto w-40"
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          aria-label="Period"
        >
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
          <option value={0}>All time</option>
        </SelectInput>
      </div>
      {!data && <p className="text-13 text-tertiary">Loading…</p>}
      {data && data.responses === 0 && (
        <EmptyState
          title="No survey answers in this period"
          body="A survey is emailed to the reporter when a ticket is resolved."
        />
      )}
      {data && data.responses > 0 && (
        <>
          <div className="flex gap-10">
            <Stat label="Average (1-5)" value={data.average?.toFixed(2) ?? "—"} />
            <Stat label="Satisfied (4-5)" value={`${data.satisfied_percent ?? 0}%`} />
            <Stat label="Answers" value={String(data.responses)} />
          </div>
          <Group title="By agent" rows={data.by_agent} />
          <Group title="By desk" rows={data.by_desk} />
          <Group title="By client" rows={data.by_client} />
          <section>
            <h2 className="mb-1 text-14 font-semibold text-primary">Recent answers</h2>
            <ul className="divide-y divide-subtle">
              {data.recent.map((r) => (
                <li key={r.ticket + r.responded_at} className="flex items-start gap-3 py-1.5 text-13">
                  <span className="w-6 font-semibold text-primary">{r.rating}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-primary">{r.title}</span>
                    {r.comment && <span className="block text-secondary">{r.comment}</span>}
                  </span>
                  <span className="w-32 truncate text-secondary">{r.client ?? "—"}</span>
                  <span className="w-20 text-tertiary">{timeAgo(r.responded_at)}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
