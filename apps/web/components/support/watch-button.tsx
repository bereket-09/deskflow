/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import { Popover, PopoverContent, PopoverTrigger } from "@makeplane/propel/components/popover";
import { setToast } from "@plane/blocks/toast";
import { cn, getFileURL } from "@plane/utils";
import { useMember } from "@/hooks/store/use-member";
import { useUser } from "@/hooks/store/user";
import { supportService } from "@/services/support.service";

type Props = { workspaceSlug: string; projectId: string; issueId: string; disabled?: boolean };

function EyeIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} className={className} aria-hidden>
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" strokeLinejoin="round" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

/**
 * Fork: Jira-style watch button for the work item header. Eye + count; the menu lists watchers,
 * starts/stops watching for you and adds other project members. Watchers are Plane subscribers.
 */
export const WatchButton = observer(function WatchButton({ workspaceSlug, projectId, issueId, disabled }: Props) {
  const { data: me } = useUser();
  const {
    getUserDetails,
    project: { getProjectMemberIds },
  } = useMember();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const { data, error, mutate } = useSWR(
    ["watchers", workspaceSlug, issueId],
    () => supportService.watchers(workspaceSlug, issueId),
    { revalidateOnFocus: false }
  );
  const list = data ?? [];
  const watching = list.some((w) => w.user === me?.id);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      await mutate();
    } catch {
      setToast({ type: "error", title: "Couldn't change watchers" });
    } finally {
      setBusy(false);
    }
  };

  // people who can't see the watcher list (e.g. guests) get no button
  if (error) return null;

  const q = query.trim().toLowerCase();
  const candidates = q
    ? (getProjectMemberIds(projectId, false) ?? [])
        .map((id) => getUserDetails(id))
        .filter((u): u is NonNullable<typeof u> => !!u && !list.some((w) => w.user === u.id))
        .filter((u) => `${u.display_name} ${u.first_name} ${u.last_name}`.toLowerCase().includes(q))
        .slice(0, 6)
    : [];

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        render={
          <button
            type="button"
            data-testid="watch-button"
            aria-label={watching ? `Watching, ${list.length} watchers` : `${list.length} watchers`}
            title={watching ? "You're watching this work item" : "Watch this work item"}
            className={cn(
              "flex h-7 items-center gap-1.5 rounded-md border border-subtle px-2 text-body-xs-medium hover:bg-layer-1",
              watching ? "text-[#0052CC]" : "text-secondary"
            )}
          />
        }
      >
        <EyeIcon className="size-4" />
        <span className="tabular-nums">{list.length}</span>
      </PopoverTrigger>
      <PopoverContent side="bottom" align="end" sideOffset={6}>
        <div className="shadow-lg w-64 rounded-md border border-subtle bg-surface-1 py-1 text-13">
          {!disabled && (
            <button
              type="button"
              disabled={busy}
              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-layer-1"
              onClick={() =>
                void run(() =>
                  watching
                    ? supportService.removeWatcher(workspaceSlug, issueId)
                    : supportService.addWatcher(workspaceSlug, issueId)
                )
              }
            >
              <EyeIcon className="size-4 text-tertiary" />
              {watching ? "Stop watching" : "Start watching"}
            </button>
          )}
          <div className="px-3 pt-2 pb-1 text-11 font-medium tracking-wide text-tertiary uppercase">
            Watching this work item
          </div>
          {list.length === 0 && <div className="px-3 py-1.5 text-tertiary">No one yet</div>}
          <div className="max-h-56 overflow-y-auto">
            {list.map((w) => (
              <div key={w.user} className="group flex items-center gap-2 px-3 py-1 hover:bg-layer-1">
                <Avatar
                  size="sm"
                  src={getFileURL(w.avatar ?? "")}
                  alt={w.name}
                  fallback={(w.name || "?").slice(0, 1).toUpperCase()}
                />
                <span className="min-w-0 flex-1 truncate text-secondary">
                  {w.name}
                  {w.user === me?.id && <span className="text-tertiary"> (you)</span>}
                </span>
                {!disabled && (
                  <button
                    type="button"
                    aria-label={`Remove ${w.name}`}
                    disabled={busy}
                    className="invisible text-tertiary group-hover:visible hover:text-primary"
                    onClick={() => void run(() => supportService.removeWatcher(workspaceSlug, issueId, w.user))}
                  >
                    ×
                  </button>
                )}
              </div>
            ))}
          </div>
          {!disabled && (
            <div className="mt-1 border-t border-subtle px-2 pt-2 pb-1">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Add watchers"
                aria-label="Add watchers"
                className="h-7 w-full rounded border border-subtle bg-surface-1 px-2 text-13 outline-none focus:border-[#4C9AFF]"
              />
              {candidates.map((u) => (
                <button
                  key={u.id}
                  type="button"
                  disabled={busy}
                  className="mt-0.5 flex w-full items-center gap-2 rounded px-1 py-1 text-left text-secondary hover:bg-layer-1"
                  onClick={() =>
                    void run(async () => {
                      await supportService.addWatcher(workspaceSlug, issueId, u.id);
                      setQuery("");
                    })
                  }
                >
                  <Avatar
                    size="sm"
                    src={getFileURL(u.avatar_url ?? "")}
                    alt={u.display_name}
                    fallback={(u.display_name || "?").slice(0, 1).toUpperCase()}
                  />
                  <span className="truncate">{u.display_name}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
});
