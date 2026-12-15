/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
import { useWorkspace } from "@/hooks/store/use-workspace";
// services
import { auditService } from "@/services/audit.service";
import type { TAuditFilters } from "@/services/audit.service";
// local
import type { Route } from "./+types/page";

const fmt = (iso: string) => new Date(iso).toLocaleString();

function AuditLogPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();
  const { currentWorkspace } = useWorkspace();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);
  const [filters, setFilters] = useState<TAuditFilters>({ page: 1 });
  const [retention, setRetention] = useState<string>("");
  const [message, setMessage] = useState<string>("");

  const { data } = useSWR(isAdmin ? ["AUDIT_LOG", workspaceSlug, JSON.stringify(filters)] : null, () =>
    auditService.list(workspaceSlug, filters)
  );
  const { data: settings, mutate: mutateSettings } = useSWR(isAdmin ? ["AUDIT_SETTINGS", workspaceSlug] : null, () =>
    auditService.getRetention(workspaceSlug)
  );

  if (workspaceUserInfo && !isAdmin) return <NotAuthorizedView section="settings" className="h-auto" />;

  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const set = (patch: Partial<TAuditFilters>) => setFilters((f) => ({ ...f, page: 1, ...patch }));
  const input = "h-8 rounded-md border border-subtle bg-surface-1 px-2 text-13 text-primary";

  const saveRetention = async () => {
    const days = Number(retention);
    try {
      await auditService.setRetention(workspaceSlug, days);
      await mutateSettings();
      setMessage("Retention saved");
    } catch (e) {
      setMessage((e as { error?: string })?.error ?? "Could not save");
    }
  };

  return (
    <SettingsContentWrapper hugging>
      <PageHead title={currentWorkspace?.name ? `${currentWorkspace.name} - Audit log` : undefined} />
      <SettingsHeading
        title="Audit log"
        description="Who did what, when and from where: sign-ins, member and permission changes, project and token changes, exports and deletes."
        control={
          <a
            className="rounded-md bg-layer-2 px-3 py-1.5 text-13 text-primary hover:bg-layer-3"
            href={auditService.exportUrl(workspaceSlug, filters)}
          >
            Export CSV
          </a>
        }
      />
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <input className={input} placeholder="Search user, target or IP" onChange={(e) => set({ q: e.target.value })} />
        <select className={input} onChange={(e) => set({ action: e.target.value })} value={filters.action ?? ""}>
          <option value="">All actions</option>
          {(data?.actions ?? []).map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
        <input
          type="date"
          className={input}
          aria-label="From"
          onChange={(e) => set({ from: e.target.value ? `${e.target.value}T00:00:00Z` : undefined })}
        />
        <input
          type="date"
          className={input}
          aria-label="To"
          onChange={(e) => set({ to: e.target.value ? `${e.target.value}T23:59:59Z` : undefined })}
        />
        <div className="ml-auto flex items-center gap-2 text-13 text-secondary">
          Keep for
          <input
            className={`${input} w-20`}
            type="number"
            min={0}
            placeholder={String(settings?.retention_days ?? 365)}
            value={retention}
            onChange={(e) => setRetention(e.target.value)}
          />
          days (0 = forever)
          <button
            className="rounded-md bg-layer-2 px-2 py-1 hover:bg-layer-3"
            onClick={saveRetention}
            disabled={retention === ""}
          >
            Save
          </button>
          {message && <span>{message}</span>}
        </div>
      </div>
      <table className="mt-4 w-full text-left text-13">
        <thead className="text-secondary">
          <tr>
            <th className="py-2 pr-3 font-medium">When</th>
            <th className="py-2 pr-3 font-medium">Who</th>
            <th className="py-2 pr-3 font-medium">Action</th>
            <th className="py-2 pr-3 font-medium">Target</th>
            <th className="py-2 pr-3 font-medium">IP</th>
            <th className="py-2 font-medium">Details</th>
          </tr>
        </thead>
        <tbody>
          {(data?.results ?? []).map((r) => (
            <tr key={r.id} className="border-t border-subtle align-top">
              <td className="py-2 pr-3 whitespace-nowrap text-secondary">{fmt(r.created_at)}</td>
              <td className="py-2 pr-3">{r.actor_email || "-"}</td>
              <td className="font-mono py-2 pr-3 text-12">{r.action}</td>
              <td className="py-2 pr-3 text-secondary">{r.target_label || r.target_type}</td>
              <td className="py-2 pr-3 text-secondary" title={r.user_agent}>
                {r.ip_address}
              </td>
              <td className="py-2 text-secondary">
                {Object.keys(r.metadata).length ? JSON.stringify(r.metadata) : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {data && data.results.length === 0 && <p className="py-6 text-secondary">No events match.</p>}
      <div className="flex items-center gap-3 py-4 text-13 text-secondary">
        <button
          disabled={(filters.page ?? 1) <= 1}
          onClick={() => setFilters((f) => ({ ...f, page: (f.page ?? 1) - 1 }))}
        >
          Previous
        </button>
        <span>
          Page {filters.page ?? 1} of {pages} ({data?.total ?? 0} events)
        </span>
        <button
          disabled={(filters.page ?? 1) >= pages}
          onClick={() => setFilters((f) => ({ ...f, page: (f.page ?? 1) + 1 }))}
        >
          Next
        </button>
      </div>
    </SettingsContentWrapper>
  );
}

export default observer(AuditLogPage);
