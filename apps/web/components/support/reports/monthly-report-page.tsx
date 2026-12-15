/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { supportService } from "@/services/support.service";
import { formatMinutes } from "../sla-chips";
import { EmptyState, Field, SelectInput, TextInput } from "../ui";

const yn = (v: boolean | null) => (v === null ? "—" : v ? "Met" : "Missed");
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v}%`);

/** Per-client monthly SLA report. The print button gives a clean page to save as PDF. */
export function MonthlySlaReport() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [customer, setCustomer] = useState("");
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const { data: customers } = useSWR(slug ? ["support-customers", slug] : null, () =>
    supportService.listCustomers(slug, { active: true })
  );
  const { data, isLoading } = useSWR(customer && month ? ["sla-monthly", slug, customer, month] : null, () =>
    supportService.monthlyReport(slug, { customer, month })
  );

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-5 p-6 print:max-w-none print:p-0">
      <div className="flex items-end gap-3 print:hidden">
        <h1 className="mr-auto text-18 font-semibold text-primary">Monthly SLA report</h1>
        <Field label="Customer">
          <SelectInput className="w-52" value={customer} onChange={(e) => setCustomer(e.target.value)}>
            <option value="">Pick a customer…</option>
            {customers?.results.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Month">
          <TextInput type="month" className="w-40" value={month} onChange={(e) => setMonth(e.target.value)} />
        </Field>
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          label="Print / save as PDF"
          disabled={!data}
          onClick={() => window.print()}
        />
        <a
          className={data ? "text-13 text-accent-primary hover:underline" : "pointer-events-none text-13 text-tertiary"}
          href={customer ? supportService.monthlyReportCsvUrl(slug, { customer, month }) : undefined}
        >
          Download CSV
        </a>
      </div>
      {!customer && <EmptyState title="Pick a customer" body="The report covers tickets opened in the chosen month." />}
      {isLoading && <p className="text-13 text-tertiary">Loading…</p>}
      {data && (
        <div className="flex flex-col gap-5">
          <div>
            <h2 className="text-20 font-semibold text-primary">
              {data.customer.name} · {data.month}
            </h2>
            <p className="text-13 text-tertiary capitalize">{data.customer.sla_tier} SLA tier</p>
          </div>
          <div className="flex flex-wrap gap-8">
            {[
              ["Tickets", data.summary.tickets],
              ["Resolved", data.summary.resolved],
              ["With a missed target", data.summary.breached],
              ["First response met", pct(data.summary.first_response_compliance)],
              ["Resolution met", pct(data.summary.resolution_compliance)],
              [
                "Avg first response",
                data.summary.avg_first_response_minutes === null
                  ? "—"
                  : formatMinutes(data.summary.avg_first_response_minutes),
              ],
              [
                "Avg resolution",
                data.summary.avg_resolution_minutes === null ? "—" : formatMinutes(data.summary.avg_resolution_minutes),
              ],
            ].map(([label, value]) => (
              <div key={label}>
                <p className="text-12 text-tertiary">{label}</p>
                <p className="text-18 font-semibold text-primary">{value}</p>
              </div>
            ))}
          </div>
          <table className="w-full text-13">
            <thead>
              <tr className="border-b border-subtle text-left text-12 text-tertiary">
                <th className="py-2 font-medium">Key</th>
                <th className="py-2 font-medium">Title</th>
                <th className="py-2 font-medium">Priority</th>
                <th className="py-2 font-medium">Opened</th>
                <th className="py-2 font-medium">First response</th>
                <th className="py-2 font-medium">Resolution</th>
              </tr>
            </thead>
            <tbody>
              {data.tickets.map((t) => (
                <tr key={t.key} className="border-b border-subtle align-top">
                  <td className="font-mono py-2 text-12 text-tertiary">{t.key}</td>
                  <td className="py-2 pr-3 text-primary">{t.name}</td>
                  <td className="py-2 text-secondary">{t.priority}</td>
                  <td className="py-2 text-secondary">{t.created_at.slice(0, 10)}</td>
                  <td className="py-2 text-secondary">
                    {t.first_response_minutes === null ? "—" : formatMinutes(t.first_response_minutes)} ·{" "}
                    {yn(t.first_response_met)}
                  </td>
                  <td className="py-2 text-secondary">
                    {t.resolution_minutes === null ? "Open" : formatMinutes(t.resolution_minutes)} ·{" "}
                    {yn(t.resolution_met)}
                    {t.reopened && " · reopened"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.tickets.length === 0 && <p className="text-13 text-tertiary">No tickets were opened this month.</p>}
          <p className="text-11 text-tertiary">
            Times are working time under the customer's SLA calendar; paused time is excluded.
          </p>
        </div>
      )}
    </div>
  );
}
