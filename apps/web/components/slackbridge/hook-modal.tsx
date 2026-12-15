/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { Checkbox, Field, Modal, TextInput, errorText } from "@/components/support/ui";
import type { TSlackEvent, TSlackHook, TSlackPriority } from "@/services/slack.service";
import { SLACK_EVENTS, SLACK_PRIORITIES, slackService } from "@/services/slack.service";

type Props = {
  workspaceSlug: string;
  projectId: string;
  /** Hook being edited; omit to add one */
  hook?: TSlackHook;
  onClose: () => void;
  onSaved: (hook: TSlackHook) => void;
};

const WEBHOOK_PATTERN = /^https:\/\/hooks\.slack(-gov)?\.com\/services\/.+/;

const toggle = <T,>(list: T[], value: T, set: (next: T[]) => void) =>
  set(list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);

export function SlackHookModal({ workspaceSlug, projectId, hook, onClose, onSaved }: Props) {
  const [name, setName] = useState(hook?.name ?? "");
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<TSlackEvent[]>(
    hook?.events ?? ["created", "assigned", "state_changed", "commented", "priority_urgent", "due_soon", "overdue"]
  );
  const [priorities, setPriorities] = useState<TSlackPriority[]>(hook?.priorities ?? []);
  const [labels, setLabels] = useState((hook?.labels ?? []).join(", "));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  // The stored URL is never sent back, so editing keeps it unless a new one is typed
  const urlOk = hook ? url === "" || WEBHOOK_PATTERN.test(url.trim()) : WEBHOOK_PATTERN.test(url.trim());
  const canSave = name.trim().length > 0 && urlOk && events.length > 0 && !saving;

  const submit = async () => {
    setSaving(true);
    setError("");
    const payload = {
      name: name.trim(),
      events,
      priorities,
      labels: labels
        .split(",")
        .map((l) => l.trim())
        .filter(Boolean),
      ...(url.trim() ? { webhook_url: url.trim() } : {}),
    };
    try {
      const saved = hook
        ? await slackService.updateHook(workspaceSlug, projectId, hook.id, payload)
        : await slackService.createHook(workspaceSlug, projectId, payload);
      onSaved(saved);
      onClose();
    } catch (err) {
      setError(errorText(err));
      setToast({
        type: "error",
        title: "Could not save the Slack hook",
        message: errorText(err),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open
      wide
      title={hook ? "Edit Slack hook" : "Add Slack hook"}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label={saving ? "Saving…" : hook ? "Save" : "Add hook"}
            disabled={!canSave}
            onClick={() => void submit()}
          />
        </>
      }
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (canSave) void submit();
        }}
      >
        <Field label="Name" hint="Shown in this list, e.g. #eng-alerts">
          <TextInput
            // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
            autoFocus
            value={name}
            maxLength={100}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        <Field
          label="Incoming webhook URL"
          hint={
            hook
              ? `Current: ${hook.webhook_url}. Leave empty to keep it.`
              : "Create one in Slack: Apps > Incoming Webhooks. It starts with https://hooks.slack.com/services/"
          }
        >
          <TextInput
            type="password"
            autoComplete="off"
            placeholder={hook ? "Unchanged" : "https://hooks.slack.com/services/T000/B000/XXXX"}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        </Field>
        {url !== "" && !urlOk && (
          <p className="text-12 text-danger-primary">That is not a Slack incoming webhook URL.</p>
        )}

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-12 font-medium text-secondary">Post a message when</legend>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {SLACK_EVENTS.map((event) => (
              <Checkbox
                key={event.value}
                label={event.label}
                hint={event.hint}
                checked={events.includes(event.value)}
                onChange={() => toggle(events, event.value, setEvents)}
              />
            ))}
          </div>
        </fieldset>

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-12 font-medium text-secondary">
            Only for these priorities (none selected = all)
          </legend>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            {SLACK_PRIORITIES.map((p) => (
              <Checkbox
                key={p.value}
                label={p.label}
                checked={priorities.includes(p.value)}
                onChange={() => toggle(priorities, p.value, setPriorities)}
              />
            ))}
          </div>
        </fieldset>

        <Field label="Only for these labels" hint="Comma separated label names. Empty means all items.">
          <TextInput value={labels} placeholder="backend, customer" onChange={(e) => setLabels(e.target.value)} />
        </Field>
        {error && <p className="text-12 text-danger-primary">{error}</p>}
      </form>
    </Modal>
  );
}
