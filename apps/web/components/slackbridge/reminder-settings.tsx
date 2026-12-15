/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { Switch } from "@makeplane/propel/components/switch";
import { setToast } from "@plane/blocks/toast";
import { Card, Field, SelectInput, TextInput, errorText } from "@/components/support/ui";
import type { TReminderSettings } from "@/services/slack.service";
import { slackService } from "@/services/slack.service";

type Props = { workspaceSlug: string; canManage: boolean };

const DAY_CHOICES = [0, 1, 2, 3, 5, 7, 14];

/** Workspace wide due date reminder rules (shared by all projects). */
export function ReminderSettingsCard({ workspaceSlug, canManage }: Props) {
  const key = `SLACK_REMINDERS_${workspaceSlug}`;
  const { data, mutate } = useSWR(key, () => slackService.reminderSettings(workspaceSlug));

  const save = async (patch: Partial<TReminderSettings>) => {
    if (!data) return;
    try {
      const saved = await slackService.updateReminderSettings(workspaceSlug, patch);
      await mutate(saved, { revalidate: false });
    } catch (err) {
      setToast({
        type: "error",
        title: "Could not save reminder settings",
        message: errorText(err),
      });
    }
  };

  if (!data) return null;
  const days = DAY_CHOICES.includes(data.days_before)
    ? DAY_CHOICES
    : // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
      [...DAY_CHOICES, data.days_before].sort((a, b) => a - b);

  return (
    <Card title="Due date reminders">
      <div className="flex flex-col gap-4">
        <p className="text-13 text-tertiary">
          Assignees get an in-app notification once a day for open items that are due soon or overdue. Slack hooks
          subscribed to Due soon or Overdue get the same reminder. These settings apply to the whole workspace.
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Remind before the due date">
            <SelectInput
              value={data.days_before}
              disabled={!canManage}
              onChange={(e) => void save({ days_before: Number(e.target.value) })}
            >
              {days.map((d) => (
                <option key={d} value={d}>
                  {d === 0 ? "On the due date" : d === 1 ? "1 day before" : `${d} days before`}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field label="Send after (workspace time)">
            <TextInput
              type="time"
              value={data.remind_at}
              disabled={!canManage}
              onChange={(e) => e.target.value && void save({ remind_at: e.target.value })}
            />
          </Field>
        </div>
        {/* oxlint-disable-next-line jsx_a11y/label-has-associated-control -- label wraps its Switch control and text (nested association) */}
        <label className="flex items-center gap-3 text-13 text-primary">
          <Switch
            size="md"
            checked={data.also_email}
            disabled={!canManage}
            onCheckedChange={(checked) => void save({ also_email: Boolean(checked) })}
          />
          Also send reminders by email
        </label>
        {!canManage && <p className="text-12 text-tertiary">Only workspace admins can change these settings.</p>}
      </div>
    </Card>
  );
}
