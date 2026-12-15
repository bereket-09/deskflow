/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { Switch } from "@makeplane/propel/components/switch";
import { setToast } from "@plane/blocks/toast";
import { Card, EmptyState, errorText, timeAgo } from "@/components/support/ui";
import type { TSlackHook } from "@/services/slack.service";
import { SLACK_EVENTS, slackService } from "@/services/slack.service";
import { SlackHookModal } from "./hook-modal";
import { ReminderSettingsCard } from "./reminder-settings";

type Props = {
  workspaceSlug: string;
  projectId: string;
  canManage: boolean;
  canManageWorkspace: boolean;
};

const eventLabel = (value: string) => SLACK_EVENTS.find((e) => e.value === value)?.label ?? value;

export function SlackHooksSection({ workspaceSlug, projectId, canManage, canManageWorkspace }: Props) {
  const key = `SLACK_HOOKS_${workspaceSlug}_${projectId}`;
  const { data: hooks, mutate, isLoading } = useSWR(key, () => slackService.listHooks(workspaceSlug, projectId));
  const [editing, setEditing] = useState<TSlackHook | "new" | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const run = async (hookId: string, action: () => Promise<void>) => {
    setBusy(hookId);
    try {
      await action();
    } catch (err) {
      setToast({ type: "error", title: "Slack", message: errorText(err) });
    } finally {
      setBusy(null);
    }
  };

  const toggleActive = (hook: TSlackHook) =>
    run(hook.id, async () => {
      const saved = await slackService.updateHook(workspaceSlug, projectId, hook.id, { is_active: !hook.is_active });
      await mutate((list) => list?.map((h) => (h.id === saved.id ? saved : h)), { revalidate: false });
    });

  const test = (hook: TSlackHook) =>
    run(hook.id, async () => {
      try {
        const result = await slackService.testHook(workspaceSlug, projectId, hook.id);
        setToast({
          type: "success",
          title: "Test message sent",
          message: `Check the channel behind "${hook.name}".`,
        });
        void result;
      } catch (err) {
        const detail = (err as { detail?: string })?.detail;
        setToast({
          type: "error",
          title: "Slack rejected the test message",
          message: detail ?? errorText(err),
        });
      }
      await mutate();
    });

  const remove = (hook: TSlackHook) => {
    if (!window.confirm(`Delete the Slack hook "${hook.name}"? Messages to it stop immediately.`)) return;
    return run(hook.id, async () => {
      await slackService.deleteHook(workspaceSlug, projectId, hook.id);
      await mutate((list) => list?.filter((h) => h.id !== hook.id), {
        revalidate: false,
      });
    });
  };

  return (
    <div className="mt-8 flex flex-col gap-4" id="slack">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="text-16 font-semibold text-primary">Slack notifications</h3>
          <p className="text-13 text-tertiary">
            Post new items, assignments, status changes, comments, urgent items and due dates to a Slack channel.
          </p>
        </div>
        {canManage && (
          <Button variant="primary" size="md" stretch="auto" label="Add hook" onClick={() => setEditing("new")} />
        )}
      </div>

      {isLoading && <p className="text-13 text-tertiary">Loading…</p>}
      {hooks && hooks.length === 0 && (
        <EmptyState
          title="No Slack hooks yet"
          body="Add an incoming webhook for a channel and choose which events it receives."
          action={
            canManage ? (
              <Button variant="secondary" size="md" stretch="auto" label="Add hook" onClick={() => setEditing("new")} />
            ) : undefined
          }
        />
      )}

      {hooks?.map((hook) => (
        <Card
          key={hook.id}
          title={hook.name}
          actions={
            canManage ? (
              <>
                <Switch
                  size="md"
                  checked={hook.is_active}
                  disabled={busy === hook.id}
                  onCheckedChange={() => void toggleActive(hook)}
                />
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label="Test"
                  disabled={busy === hook.id}
                  onClick={() => void test(hook)}
                />
                <Button variant="secondary" size="sm" stretch="auto" label="Edit" onClick={() => setEditing(hook)} />
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label="Delete"
                  disabled={busy === hook.id}
                  onClick={() => void remove(hook)}
                />
              </>
            ) : (
              <span className="text-12 text-tertiary">{hook.is_active ? "Active" : "Paused"}</span>
            )
          }
        >
          <div className="flex flex-col gap-2 text-13">
            <div className="flex flex-wrap gap-1.5">
              {hook.events.map((event) => (
                <span key={event} className="rounded-full bg-layer-1 px-2 py-0.5 text-12 text-secondary">
                  {eventLabel(event)}
                </span>
              ))}
            </div>
            <p className="text-tertiary">
              <span className="font-mono text-12">{hook.webhook_url}</span>
              {hook.priorities.length > 0 && <> · priorities: {hook.priorities.join(", ")}</>}
              {hook.labels.length > 0 && <> · labels: {hook.labels.join(", ")}</>}
            </p>
            {hook.last_status && (
              <p className={hook.last_status === "ok" ? "text-12 text-tertiary" : "text-12 text-danger-primary"}>
                {hook.last_status === "ok"
                  ? `Last delivered ${timeAgo(hook.last_sent_at)}`
                  : `Last delivery failed ${timeAgo(hook.last_sent_at)}: ${hook.last_error}`}
              </p>
            )}
          </div>
        </Card>
      ))}

      <ReminderSettingsCard workspaceSlug={workspaceSlug} canManage={canManageWorkspace} />

      {editing && (
        <SlackHookModal
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          hook={editing === "new" ? undefined : editing}
          onClose={() => setEditing(null)}
          onSaved={() => void mutate()}
        />
      )}
    </div>
  );
}
