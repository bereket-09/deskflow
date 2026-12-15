/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import { StatusLozenge } from "@/components/common/status-lozenge";
import { Checkbox, EmptyState, SelectInput, TextInput, errorText, timeAgo } from "@/components/support/ui";
import { statusPageAdminService } from "@/services/status-page.service";

/** Workspace admins switch the public status page on and choose which major incidents appear on it. */
export function StatusPageAdmin() {
  const slug = useParams().workspaceSlug?.toString() ?? "";
  const {
    data: cfg,
    mutate: mutateCfg,
    error,
  } = useSWR(slug ? ["status-cfg", slug] : null, () => statusPageAdminService.getSettings(slug));
  const { data: incidents, mutate } = useSWR(slug ? ["status-incidents", slug] : null, () =>
    statusPageAdminService.listIncidents(slug)
  );

  const { data: components, mutate: mutateComponents } = useSWR(slug ? ["status-components", slug] : null, () =>
    statusPageAdminService.listComponents(slug)
  );
  const [newComponent, setNewComponent] = useState("");
  const { data: subscribers, mutate: mutateSubscribers } = useSWR(slug ? ["status-subscribers", slug] : null, () =>
    statusPageAdminService.listSubscribers(slug)
  );

  const run = async (fn: () => Promise<unknown>, after: () => Promise<unknown>) => {
    try {
      await fn();
      await after();
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    }
  };

  if (error) return <EmptyState title="Not available" body="Only workspace members can see this page." />;
  const link = cfg ? `${window.location.origin}${cfg.url}` : "";
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6 p-6">
      <div>
        <h1 className="text-18 font-semibold text-primary">Status page</h1>
        <p className="text-13 text-tertiary">
          A public page, no sign-in needed, showing the major incidents you choose and the last 90 days.
        </p>
      </div>
      {cfg && (
        <div className="flex flex-col gap-3">
          <Checkbox
            checked={cfg.is_enabled}
            onChange={(on) =>
              void run(() => statusPageAdminService.updateSettings(slug, { is_enabled: on }), mutateCfg)
            }
            label="Publish the status page"
            hint="Off by default. When off, the public address shows nothing."
          />
          <div className="flex items-center gap-3">
            <TextInput
              aria-label="Page title"
              defaultValue={cfg.title}
              placeholder="Page title (defaults to the workspace name)"
              className="max-w-sm"
              onBlur={(e) => {
                if (e.target.value !== cfg.title)
                  void run(() => statusPageAdminService.updateSettings(slug, { title: e.target.value }), mutateCfg);
              }}
            />
            {cfg.is_enabled && (
              <a
                href={cfg.url}
                target="_blank"
                rel="noreferrer"
                className="text-13 font-medium text-accent-primary hover:underline"
              >
                {link}
              </a>
            )}
          </div>
        </div>
      )}
      <div>
        <h2 className="text-14 font-medium text-primary">Components</h2>
        <p className="mb-2 text-12 text-tertiary">
          Parts of your product shown on the page, for example API or Mobile app. Each incident picks the ones it
          affects.
        </p>
        <ul className="divide-y divide-subtle">
          {(components ?? []).map((c) => (
            <li key={c.id} className="flex items-center gap-3 py-1.5 text-13">
              <TextInput
                aria-label={`Rename ${c.name}`}
                defaultValue={c.name}
                className="max-w-xs"
                onBlur={(e) => {
                  const name = e.target.value.trim();
                  if (name && name !== c.name)
                    void run(() => statusPageAdminService.renameComponent(slug, c.id, name), mutateComponents);
                }}
              />
              <button
                type="button"
                className="text-12 text-tertiary hover:text-primary hover:underline"
                onClick={() =>
                  void run(
                    () => statusPageAdminService.removeComponent(slug, c.id),
                    () => Promise.all([mutateComponents(), mutate()])
                  )
                }
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
        <form
          className="mt-2 flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const name = newComponent.trim();
            if (!name) return;
            void run(() => statusPageAdminService.addComponent(slug, name), mutateComponents).then(() =>
              setNewComponent("")
            );
          }}
        >
          <TextInput
            aria-label="New component"
            value={newComponent}
            onChange={(e) => setNewComponent(e.target.value)}
            placeholder="Add a component"
            className="max-w-xs"
          />
          <button type="submit" className="text-13 font-medium text-accent-primary hover:underline">
            Add
          </button>
        </form>
      </div>
      <div>
        <h2 className="text-14 font-medium text-primary">Incidents</h2>
        <p className="mb-2 text-12 text-tertiary">
          Only incidents ticked here are shown, with their updates. Ticket details, customers and staff names never are.
        </p>
        {!incidents || incidents.length === 0 ? (
          <EmptyState title="No major incidents" body="Create one from the Incidents tab." />
        ) : (
          <ul className="divide-y divide-subtle">
            {incidents.map((i) => (
              <li
                key={i.id}
                className="grid grid-cols-[1.5rem_minmax(0,1fr)_7rem_8rem_8rem] items-center gap-3 py-2 text-13"
              >
                <input
                  type="checkbox"
                  aria-label={`Show ${i.title} on the status page`}
                  checked={i.is_public}
                  onChange={(e) =>
                    void run(
                      () => statusPageAdminService.updateIncident(slug, i.id, { is_public: e.target.checked }),
                      mutate
                    )
                  }
                />
                <span className="truncate text-primary">{i.title}</span>
                <StatusLozenge
                  name={i.is_resolved ? "Resolved" : "Open"}
                  group={i.is_resolved ? "completed" : "started"}
                  size="sm"
                />
                <SelectInput
                  aria-label="Impact"
                  value={i.impact}
                  onChange={(e) =>
                    void run(
                      () =>
                        statusPageAdminService.updateIncident(slug, i.id, {
                          impact: e.target.value as "degraded" | "outage",
                        }),
                      mutate
                    )
                  }
                >
                  <option value="degraded">Degraded</option>
                  <option value="outage">Outage</option>
                </SelectInput>
                <span className="text-12 text-tertiary">{timeAgo(i.created_at)}</span>
                {i.is_public && (components ?? []).length > 0 && (
                  <div className="col-start-2 col-end-6 flex flex-wrap items-center gap-x-3 gap-y-1 text-12 text-secondary">
                    <span className="text-tertiary">Affects</span>
                    {(components ?? []).map((c) => (
                      <label key={c.id} className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={i.components.includes(c.id)}
                          onChange={(e) =>
                            void run(
                              () =>
                                statusPageAdminService.updateIncident(slug, i.id, {
                                  components: e.target.checked
                                    ? [...i.components, c.id]
                                    : i.components.filter((x) => x !== c.id),
                                }),
                              mutate
                            )
                          }
                        />
                        {c.name}
                      </label>
                    ))}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h2 className="text-14 font-medium text-primary">Email subscribers</h2>
        <p className="mb-2 text-12 text-tertiary">
          People who asked for status emails on the public page. Pending addresses have not clicked the confirmation
          link yet and get nothing.
        </p>
        {!subscribers || subscribers.length === 0 ? (
          <p className="text-13 text-tertiary">No subscribers yet.</p>
        ) : (
          <ul className="divide-y divide-subtle">
            {subscribers.map((s) => (
              <li
                key={s.id}
                className="grid grid-cols-[minmax(0,1fr)_7rem_minmax(0,1fr)_4rem] items-center gap-3 py-1.5 text-13"
              >
                <span className="truncate text-primary">{s.email}</span>
                <span className="text-12 text-secondary">
                  {s.state === "active" ? "Subscribed" : s.state === "pending" ? "Pending" : "Unsubscribed"}
                </span>
                <span className="truncate text-12 text-tertiary">
                  {s.components.length === 0
                    ? "All components"
                    : (components ?? [])
                        .filter((c) => s.components.includes(c.id))
                        .map((c) => c.name)
                        .join(", ")}
                </span>
                <button
                  type="button"
                  className="text-right text-12 text-tertiary hover:text-primary hover:underline"
                  onClick={() => void run(() => statusPageAdminService.removeSubscriber(slug, s.id), mutateSubscribers)}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
