/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { supportService } from "@/services/support.service";
import type { TCustomer } from "@/services/support.service";
import { EmptyState, TextInput, TierBadge, errorText } from "../ui";
import { CustomerFormModal } from "./customer-form";

export function CustomerList() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState(false);
  const [saving, setSaving] = useState(false);

  const { data, isLoading, mutate } = useSWR(slug ? ["support-customers-list", slug, search] : null, () =>
    supportService.listCustomers(slug, { search: search || undefined })
  );

  const create = async (payload: Partial<TCustomer>) => {
    setSaving(true);
    try {
      const customer = await supportService.createCustomer(slug, payload);
      setToast({ type: "success", title: "Customer added", message: customer.name });
      setCreating(false);
      void mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not add customer", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  const { data: regions } = useSWR(slug ? ["support-regions", slug] : null, () => supportService.listRegions(slug));
  const regionCode = (id?: string | null) => (id ? (regions?.find((r) => r.id === id)?.code ?? "") : "");
  const customers = data?.results ?? [];

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-6">
      <div className="flex items-center gap-3">
        <div>
          <h1 className="text-18 font-semibold text-primary">Customers</h1>
          <p className="text-13 text-tertiary">Client organisations, their contacts and their ticket history.</p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <TextInput
            className="w-64"
            placeholder="Search by name or domain"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Button variant="primary" size="md" stretch="auto" label="Add customer" onClick={() => setCreating(true)} />
        </div>
      </div>

      {!isLoading && customers.length === 0 ? (
        <EmptyState
          title={search ? "No customers match" : "No customers yet"}
          body="Add the organisations you support. Email from their domains will be matched to them automatically."
        />
      ) : (
        <div className="overflow-hidden rounded-lg border border-subtle">
          <table className="w-full text-13">
            <thead className="bg-layer-1">
              <tr className="text-left text-12 text-tertiary">
                <th className="px-4 py-2 font-medium">Organisation</th>
                <th className="py-2 font-medium">Domains</th>
                <th className="py-2 font-medium">SLA</th>
                <th className="py-2 font-medium">Region</th>
                <th className="py-2 font-medium">Contacts</th>
                <th className="py-2 pr-4 font-medium">Open tickets</th>
              </tr>
            </thead>
            <tbody>
              {customers.map((c) => (
                <tr key={c.id} className="border-t border-subtle hover:bg-layer-transparent-hover">
                  <td className="px-4 py-2.5">
                    <Link
                      href={`/${slug}/support/customers/${c.id}/`}
                      className="font-medium text-primary hover:underline"
                    >
                      {c.name}
                    </Link>
                    {!c.is_active && <span className="ml-2 text-11 text-tertiary">(inactive)</span>}
                    {c.contract_reference && <div className="text-11 text-tertiary">{c.contract_reference}</div>}
                  </td>
                  <td className="py-2.5 text-secondary">{c.email_domains.join(", ") || "—"}</td>
                  <td className="py-2.5">
                    <TierBadge tier={c.sla_tier} />
                  </td>
                  <td className="py-2.5 text-secondary">{regionCode(c.region) || "—"}</td>
                  <td className="py-2.5 text-secondary">{c.contact_count ?? 0}</td>
                  <td className="py-2.5 pr-4">
                    <span className={c.open_tickets ? "font-medium text-primary" : "text-tertiary"}>
                      {c.open_tickets ?? 0}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <CustomerFormModal
        open={creating}
        title="Add customer"
        saving={saving}
        onClose={() => setCreating(false)}
        onSubmit={create}
      />
    </div>
  );
}
