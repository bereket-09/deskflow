/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import type { TSLAStats } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { formatMinutes } from "../sla-chips";
import { EmptyState, SelectInput } from "../ui";

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v}%`);

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="min-w-32 flex-1">
      <p className="text-12 text-tertiary">{label}</p>
      <p className="mt-0.5 text-20 font-semibold text-primary">{value}</p>
      {hint && <p className="text-11 text-tertiary">{hint}</p>}
    </div>
  );
}

function StatsCells({ s }: { s: TSLAStats }) {
  return (
    <>
      <td className="py-2 text-secondary">{pct(s.first_response_compliance)}</td>
      <td className="py-2 text-secondary">{pct(s.resolution_compliance)}</td>
      <td className="py-2 text-secondary">
        {s.avg_first_response_minutes === null ? "—" : formatMinutes(s.avg_first_response_minutes)}
      </td>
      <td className="py-2 text-secondary">
        {s.avg_resolution_minutes === null ? "—" : formatMinutes(s.avg_resolution_minutes)}
      </td>
      <td className="py-2 text-secondary">{pct(s.reopen_rate)}</td>
    </>
  );
}

const HEAD = ["First response met", "Resolution met", "Avg first response", "Avg resolution", "Reopen rate"];

export function SupportDashboard() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [desk, setDesk] = useState("all");
  const [days, setDays] = useState(30);
  const { data: desks } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));
  const { data, isLoading, error } = useSWR(slug ? ["support-dashboard", slug, desk, days] : null, () =>
    supportService.dashboard(slug, { desk, days })
  );
  const max = Math.max(1, ...(data?.volume.map((v) => Math.max(v.created, v.resolved)) ?? [1]));

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 p-6">
      <div className="flex items-center gap-3">
        <h1 className="text-18 font-semibold text-primary">Support dashboard</h1>
        <div className="ml-auto flex gap-2">
          <SelectInput className="w-44" value={desk} onChange={(e) => setDesk(e.target.value)} aria-label="Desk">
            <option value="all">All desks</option>
            {desks?.map((d) => (
              <option key={d.id} value={d.id}>
                {d.display_name || d.project_name}
              </option>
            ))}
          </SelectInput>
          <SelectInput
            className="w-36"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            aria-label="Period"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </SelectInput>
        </div>
      </div>
      {error && (
        <EmptyState
          title="Nothing to show"
          body="Set up a support desk first, and make sure you are a member of its project."
        />
      )}
      {isLoading && <p className="text-13 text-tertiary">Loading…</p>}
      {data && (
        <>
          <div className="flex flex-wrap gap-6">
            <Stat label="Opened" value={data.totals.created} hint={`last ${data.days} days`} />
            <Stat label="Open backlog" value={data.totals.open} hint={`${data.totals.unassigned} unassigned`} />
            <Stat label="About to breach" value={data.totals.breach_soon} />
            <Stat label="Breached" value={data.totals.breached} />
            <Stat label="First response met" value={pct(data.sla.first_response_compliance)} />
            <Stat label="Resolution met" value={pct(data.sla.resolution_compliance)} />
            <Stat
              label="Avg first response"
              value={
                data.sla.avg_first_response_minutes === null ? "—" : formatMinutes(data.sla.avg_first_response_minutes)
              }
            />
            <Stat
              label="Avg resolution"
              value={data.sla.avg_resolution_minutes === null ? "—" : formatMinutes(data.sla.avg_resolution_minutes)}
            />
            <Stat label="Reopen rate" value={pct(data.sla.reopen_rate)} />
          </div>

          <section>
            <h2 className="mb-2 text-14 font-semibold text-primary">Volume</h2>
            <div className="flex h-28 items-end gap-0.5" role="img" aria-label="Tickets opened and resolved per day">
              {data.volume.map((v) => (
                <div
                  key={v.date}
                  className="flex h-full flex-1 items-end gap-px"
                  title={`${v.date}: ${v.created} opened, ${v.resolved} resolved`}
                >
                  <div className="flex-1 rounded-t-sm bg-[#4C9AFF]" style={{ height: `${(v.created / max) * 100}%` }} />
                  <div
                    className="flex-1 rounded-t-sm bg-[#57D9A3]"
                    style={{ height: `${(v.resolved / max) * 100}%` }}
                  />
                </div>
              ))}
            </div>
            <p className="mt-1 text-11 text-tertiary">
              <span className="mr-3">
                <span className="mr-1 inline-block size-2 rounded-sm bg-[#4C9AFF]" />
                Opened
              </span>
              <span>
                <span className="mr-1 inline-block size-2 rounded-sm bg-[#57D9A3]" />
                Resolved
              </span>
            </p>
          </section>

          <section className="grid grid-cols-3 gap-6">
            <div>
              <h2 className="mb-2 text-14 font-semibold text-primary">Backlog by priority</h2>
              {data.backlog.by_priority.map((p) => (
                <p key={p.priority} className="flex justify-between py-0.5 text-13 text-secondary">
                  <span>{p.label}</span>
                  <span>{p.count}</span>
                </p>
              ))}
            </div>
            <div>
              <h2 className="mb-2 text-14 font-semibold text-primary">Backlog by age</h2>
              {data.backlog.by_age.map((p) => (
                <p key={p.bucket} className="flex justify-between py-0.5 text-13 text-secondary">
                  <span>{p.bucket}</span>
                  <span>{p.count}</span>
                </p>
              ))}
            </div>
            <div>
              <h2 className="mb-2 text-14 font-semibold text-primary">Backlog by status</h2>
              {data.backlog.by_state.map((p) => (
                <p key={p.state} className="flex justify-between py-0.5 text-13 text-secondary">
                  <span>{p.state}</span>
                  <span>{p.count}</span>
                </p>
              ))}
            </div>
          </section>

          <section>
            <h2 className="mb-2 text-14 font-semibold text-primary">By agent</h2>
            <table className="w-full text-13">
              <thead>
                <tr className="border-b border-subtle text-left text-12 text-tertiary">
                  <th className="py-2 font-medium">Agent</th>
                  <th className="py-2 font-medium">Open</th>
                  <th className="py-2 font-medium">Handled</th>
                  {HEAD.map((h) => (
                    <th key={h} className="py-2 font-medium">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.by_agent.map((a) => (
                  <tr key={a.user} className="border-b border-subtle">
                    <td className="py-2 text-primary">{a.name}</td>
                    <td className="py-2 text-secondary">{a.open}</td>
                    <td className="py-2 text-secondary">{a.handled}</td>
                    <StatsCells s={a} />
                  </tr>
                ))}
              </tbody>
            </table>
            {data.by_agent.length === 0 && (
              <p className="py-3 text-13 text-tertiary">No assigned tickets in this period.</p>
            )}
          </section>

          {data.by_desk.length > 0 && (
            <section>
              <h2 className="mb-2 text-14 font-semibold text-primary">By team (desk)</h2>
              <table className="w-full text-13">
                <thead>
                  <tr className="border-b border-subtle text-left text-12 text-tertiary">
                    <th className="py-2 font-medium">Desk</th>
                    <th className="py-2 font-medium">Open</th>
                    <th className="py-2 font-medium">Opened</th>
                    {HEAD.map((h) => (
                      <th key={h} className="py-2 font-medium">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.by_desk.map((d) => (
                    <tr key={d.desk} className="border-b border-subtle">
                      <td className="py-2 text-primary">{d.name}</td>
                      <td className="py-2 text-secondary">{d.open}</td>
                      <td className="py-2 text-secondary">{d.created}</td>
                      <StatsCells s={d} />
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </>
      )}
    </div>
  );
}
