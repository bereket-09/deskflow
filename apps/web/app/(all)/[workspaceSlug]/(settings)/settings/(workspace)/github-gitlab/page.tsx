/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
import { useWorkspace } from "@/hooks/store/use-workspace";
import { useConfirm } from "@/hooks/use-confirm";
// services
import { vcsService } from "@/services/vcs.service";
import type { TVcsConnection, TVcsProvider } from "@/services/vcs.service";
// local
import type { Route } from "./+types/page";

const input = "h-8 rounded-md border border-subtle bg-surface-1 px-2 text-13 text-primary";
const quiet = "rounded-md bg-layer-2 px-3 py-1.5 text-13 text-primary hover:bg-layer-3";
const PROVIDER_LABEL: Record<TVcsProvider, string> = { github: "GitHub", gitlab: "GitLab" };

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "No delivery yet");

function GitHubGitLabPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();
  const { currentWorkspace } = useWorkspace();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);
  const [provider, setProvider] = useState<TVcsProvider>("github");
  const [name, setName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [error, setError] = useState("");
  // The secret is only returned on create / rotate: keep it on screen until dismissed
  const [fresh, setFresh] = useState<TVcsConnection | null>(null);
  const { confirm, dialog: confirmDialog } = useConfirm();

  const { data, mutate } = useSWR(isAdmin ? ["VCS_CONNECTIONS", workspaceSlug] : null, () =>
    vcsService.list(workspaceSlug)
  );

  if (workspaceUserInfo && !isAdmin) return <NotAuthorizedView section="settings" className="h-auto" />;

  const run = async (action: () => Promise<unknown>) => {
    setError("");
    try {
      await action();
      await mutate();
    } catch (e) {
      const err = e as Record<string, unknown>;
      setError(String(err?.detail ?? Object.values(err ?? {})[0] ?? "Something went wrong"));
    }
  };

  const add = () =>
    run(async () => {
      const created = await vcsService.create(workspaceSlug, { provider, name, base_url: baseUrl });
      setFresh(created);
      setName("");
      setBaseUrl("");
    });

  return (
    <SettingsContentWrapper hugging>
      {confirmDialog}
      <PageHead title={currentWorkspace?.name ? `${currentWorkspace.name} - GitHub / GitLab` : undefined} />
      <SettingsHeading
        title="GitHub / GitLab"
        description="Link branches, commits and pull requests to work items by key (for example TAL-123). Add a connection, then paste its webhook URL and secret into the repository or organization webhook settings."
      />

      {fresh?.secret && (
        <div className="mt-4 rounded-md bg-layer-2 p-3 text-13">
          <p className="text-primary">
            Copy these into the {PROVIDER_LABEL[fresh.provider]} webhook settings now. The secret is shown only once.
          </p>
          <dl className="mt-2 grid grid-cols-[110px_1fr] gap-y-1">
            <dt className="text-secondary">Webhook URL</dt>
            <dd className="font-mono text-12 break-all select-all">{fresh.webhook_url}</dd>
            <dt className="text-secondary">{fresh.provider === "github" ? "Secret" : "Secret token"}</dt>
            <dd className="font-mono text-12 break-all select-all">{fresh.secret}</dd>
            <dt className="text-secondary">Content type</dt>
            <dd>application/json</dd>
            <dt className="text-secondary">Events</dt>
            <dd>
              {fresh.provider === "github"
                ? "Pushes, Branch or tag creation, Pull requests"
                : "Push events, Merge request events"}
            </dd>
          </dl>
          <button className={`${quiet} mt-3`} onClick={() => setFresh(null)}>
            I have copied it
          </button>
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <select
          className={input}
          aria-label="Provider"
          value={provider}
          onChange={(e) => setProvider(e.target.value as TVcsProvider)}
        >
          <option value="github">GitHub</option>
          <option value="gitlab">GitLab</option>
        </select>
        <input
          className={`${input} w-56`}
          placeholder="Name, for example Fabrikam repos"
          value={name}
          maxLength={100}
          onChange={(e) => setName(e.target.value)}
        />
        <input
          className={`${input} w-64`}
          placeholder="Base URL (self-hosted only)"
          value={baseUrl}
          onChange={(e) => setBaseUrl(e.target.value)}
        />
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          label="Add connection"
          disabled={!name.trim()}
          onClick={() => void add()}
        />
      </div>
      {error && <p className="mt-2 text-13 text-danger-primary">{error}</p>}

      <table className="mt-6 w-full text-left text-13">
        <thead className="text-secondary">
          <tr>
            <th className="py-2 pr-3 font-medium">Connection</th>
            <th className="py-2 pr-3 font-medium">Webhook URL</th>
            <th className="py-2 pr-3 font-medium">Last delivery</th>
            <th className="py-2 pr-3 font-medium">Move on merge</th>
            <th className="py-2 font-medium" />
          </tr>
        </thead>
        <tbody>
          {(data ?? []).map((c) => (
            <tr key={c.id} className="border-t border-subtle align-top">
              <td className="py-2 pr-3">
                <div className="text-primary">{c.name}</div>
                <div className="text-12 text-secondary">
                  {PROVIDER_LABEL[c.provider]}
                  {c.base_url ? ` · ${c.base_url}` : ""}
                  {!c.is_active ? " · paused" : ""}
                </div>
              </td>
              <td className="font-mono py-2 pr-3 text-12 break-all select-all">{c.webhook_url}</td>
              <td className="py-2 pr-3 whitespace-nowrap text-secondary">
                <div>{when(c.last_delivery_at)}</div>
                {c.last_delivery_at && (
                  <div className="text-12">
                    {c.last_status}
                    {c.last_event ? ` · ${c.last_event}` : ""}
                    {c.last_error ? ` · ${c.last_error}` : ""}
                  </div>
                )}
              </td>
              <td className="py-2 pr-3">
                <label className="flex items-center gap-2 text-secondary">
                  <input
                    type="checkbox"
                    checked={c.move_on_merge}
                    onChange={(e) =>
                      run(() => vcsService.update(workspaceSlug, c.id, { move_on_merge: e.target.checked }))
                    }
                  />
                  Move to Done
                </label>
              </td>
              <td className="py-2 text-right whitespace-nowrap">
                <button
                  className="mr-2 text-secondary hover:text-primary"
                  onClick={() => run(() => vcsService.update(workspaceSlug, c.id, { is_active: !c.is_active }))}
                >
                  {c.is_active ? "Pause" : "Resume"}
                </button>
                <button
                  className="mr-2 text-secondary hover:text-primary"
                  onClick={async () => {
                    const ok = await confirm({
                      title: "Generate a new secret?",
                      content: "The old one stops working immediately.",
                      variant: "warning",
                      confirmText: "Generate",
                    });
                    if (ok) await run(async () => setFresh(await vcsService.rotateSecret(workspaceSlug, c.id)));
                  }}
                >
                  New secret
                </button>
                <button
                  className="text-secondary hover:text-danger-primary"
                  onClick={async () => {
                    const ok = await confirm({
                      title: `Delete ${c.name}?`,
                      content: "Its links are removed from work items.",
                    });
                    if (ok) await run(() => vcsService.remove(workspaceSlug, c.id));
                  }}
                >
                  Delete
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {data && data.length === 0 && <p className="py-6 text-secondary">No connections yet.</p>}
      <p className="mt-6 text-12 text-secondary">
        Items are matched by key in branch names, commit messages and pull request titles or descriptions. Turn on
        &quot;Move to Done&quot; to move linked items to the project&apos;s first completed status when a pull request
        or merge request merges; workflow rules still apply.
      </p>
    </SettingsContentWrapper>
  );
}

export default observer(GitHubGitLabPage);
