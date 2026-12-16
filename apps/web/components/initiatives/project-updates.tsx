/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { SelectInput, TextArea, errorText, timeAgo } from "@/components/support/ui";
import { useConfirm } from "@/hooks/use-confirm";
import { initiativesService } from "@/services/initiatives.service";
import type { TProjectHealth } from "@/services/initiatives.service";
import { HEALTH_LABEL, HealthChip, PersonAvatar } from "./common";

/** Fork: latest project health, hooked to the same SWR key the updates page refreshes. */
export function useProjectHealth(workspaceSlug: string) {
  const { data } = useSWR(
    workspaceSlug ? ["project-health", workspaceSlug] : null,
    () => initiativesService.projectHealth(workspaceSlug),
    { revalidateOnFocus: false, shouldRetryOnError: false }
  );
  return data;
}

export function ProjectHealthChip({
  workspaceSlug,
  projectId,
  className,
}: {
  workspaceSlug: string;
  projectId: string;
  className?: string;
}) {
  const health = useProjectHealth(workspaceSlug)?.[projectId];
  if (!health) return null;
  return <HealthChip health={health.health} className={className} />;
}

/** Fork: project status updates (health + text), newest first, with a composer. */
export function ProjectUpdatesPage({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const { mutate: globalMutate } = useSWRConfig();
  const { data, error, mutate } = useSWR(
    ["project-updates", workspaceSlug, projectId],
    () => initiativesService.projectUpdates(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );
  const [health, setHealth] = useState<TProjectHealth>("on_track");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const { confirm, dialog: confirmDialog } = useConfirm();

  const refresh = async () => {
    await mutate();
    void globalMutate(["project-health", workspaceSlug]);
  };
  const post = async () => {
    setBusy(true);
    try {
      await initiativesService.postProjectUpdate(workspaceSlug, projectId, { health, text });
      setText("");
      await refresh();
    } catch (err) {
      setToast({ type: "error", title: "Could not post the update", message: errorText(err) });
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id: string) => {
    const ok = await confirm({
      title: "Delete this update?",
      content: "The update is removed for everyone. This cannot be undone.",
    });
    if (!ok) return;
    try {
      await initiativesService.deleteProjectUpdate(workspaceSlug, projectId, id);
      await refresh();
    } catch (err) {
      setToast({ type: "error", title: "Could not delete the update", message: errorText(err) });
    }
  };

  return (
    <div className="h-full overflow-y-auto px-8 py-6">
      {confirmDialog}
      <h1 className="text-h4-semibold text-primary">Updates</h1>
      <p className="mt-1 text-13 text-tertiary">
        Post how the project is doing. The latest health shows on the projects list.
      </p>

      <div className="mt-5 max-w-3xl rounded-md border border-subtle p-3">
        <div className="flex items-center gap-3">
          <SelectInput
            aria-label="Health"
            className="w-36"
            value={health}
            onChange={(e) => setHealth(e.target.value as TProjectHealth)}
          >
            {(Object.keys(HEALTH_LABEL) as TProjectHealth[]).map((h) => (
              <option key={h} value={h}>
                {HEALTH_LABEL[h]}
              </option>
            ))}
          </SelectInput>
          <HealthChip health={health} />
        </div>
        <TextArea
          className="mt-3"
          placeholder="What happened this week? What is blocked?"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="mt-3 flex justify-end">
          <Button variant="primary" size="md" stretch="auto" label="Post update" loading={busy} onClick={post} />
        </div>
      </div>

      {error && <p className="mt-6 text-13 text-tertiary">Couldn&apos;t load updates.</p>}
      {!data && !error && <p className="mt-6 text-13 text-tertiary">Loading…</p>}
      {data && data.length === 0 && <p className="mt-6 text-13 text-tertiary">No updates yet.</p>}
      <div className={cn("mt-4 max-w-3xl", data?.length ? "border-t border-subtle" : "")}>
        {data?.map((u) => (
          <article key={u.id} className="border-b border-subtle py-3">
            <div className="flex items-center gap-3">
              <PersonAvatar person={u.author} />
              <span className="text-12 text-tertiary" title={new Date(u.created_at).toLocaleString()}>
                {timeAgo(u.created_at)}
              </span>
              <HealthChip health={u.health} />
              <button
                type="button"
                onClick={() => remove(u.id)}
                className="ml-auto text-12 text-tertiary hover:text-primary"
              >
                Delete
              </button>
            </div>
            {u.text && <p className="mt-2 text-13 whitespace-pre-wrap text-primary">{u.text}</p>}
          </article>
        ))}
      </div>
    </div>
  );
}
