/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import useSWR from "swr";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { EstimateSelect } from "@/components/dropdowns/estimate/estimate-select";
import { Checkbox, Field, Modal, SelectInput, TextArea, TextInput, errorText } from "@/components/support/ui";
import { useProjectConfig } from "@/components/work-types/use-work-types";
import { useLabel } from "@/hooks/store/use-label";
import { useMember } from "@/hooks/store/use-member";
import type { TRecurringFrequency, TRecurringPayload, TRecurringRule } from "@/services/recurring.service";
import { recurringService } from "@/services/recurring.service";
import { workflowsService } from "@/services/workflows.service";

const PRIORITIES = ["none", "urgent", "high", "medium", "low"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const FREQUENCIES: { value: TRecurringFrequency; label: string }[] = [
  { value: "daily", label: "Every day" },
  { value: "weekly", label: "Weekly, on chosen days" },
  { value: "monthly", label: "Monthly, on a day of the month" },
  { value: "interval", label: "Every N days" },
];

const today = () => new Date().toISOString().slice(0, 10);
const strip = (html: string) =>
  html
    .replace(/<\/p>\s*<p>/g, "\n")
    .replace(/<[^>]*>/g, "")
    .trim();
const escapeHtml = (text: string) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const toHtml = (text: string) =>
  text
    .split(/\n+/)
    .filter((line) => line.trim())
    .map((line) => `<p>${escapeHtml(line)}</p>`)
    .join("") || "<p></p>";

const timeZones = (): string[] => {
  try {
    return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone");
  } catch {
    return ["UTC"];
  }
};

type Props = {
  workspaceSlug: string;
  projectId: string;
  /** An existing rule to edit, or null to create one. */
  rule: TRecurringRule | null;
  /** Values to start a new rule from, e.g. a work item ("Make recurring"). */
  prefill?: TRecurringPayload;
  onClose: () => void;
  onSaved: () => void;
};

const chips = (ids: string[], label: (id: string) => string, onRemove: (id: string) => void) =>
  ids.length > 0 && (
    <div className="flex flex-wrap gap-1.5">
      {ids.map((id) => (
        <button
          key={id}
          type="button"
          className="rounded-full bg-layer-1 px-2 py-0.5 text-12 text-secondary hover:text-primary"
          onClick={() => onRemove(id)}
          title="Remove"
        >
          {label(id)} ×
        </button>
      ))}
    </div>
  );

export const RecurringRuleModal = observer(function RecurringRuleModal(props: Props) {
  const { workspaceSlug, projectId, rule, prefill, onClose, onSaved } = props;
  const init = rule ?? prefill ?? {};
  const { getProjectLabels } = useLabel();
  const {
    project: { getProjectMemberIds },
    getUserDetails,
  } = useMember();
  const { data: states } = useSWR(["wf-states", workspaceSlug, projectId], () =>
    workflowsService.getProjectStates(workspaceSlug, projectId)
  );
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  const labels = getProjectLabels(projectId) ?? [];
  const memberIds = getProjectMemberIds(projectId, false) ?? [];
  const zones = useMemo(timeZones, []);

  const [name, setName] = useState(init.name ?? "");
  const [title, setTitle] = useState(init.title ?? "");
  const [description, setDescription] = useState(strip(init.description_html ?? ""));
  const [descriptionDirty, setDescriptionDirty] = useState(false);
  const [typeId, setTypeId] = useState(init.type_id ?? "");
  const [priority, setPriority] = useState(init.priority ?? "none");
  const [stateId, setStateId] = useState(init.state_id ?? "");
  const [estimateId, setEstimateId] = useState<string | null>(init.estimate_point_id ?? null);
  const [assignees, setAssignees] = useState<string[]>(init.assignee_ids ?? []);
  const [labelIds, setLabelIds] = useState<string[]>(init.label_ids ?? []);
  const [sprint, setSprint] = useState(init.add_to_active_sprint ?? false);
  const [frequency, setFrequency] = useState<TRecurringFrequency>(init.frequency ?? "weekly");
  const [weekdays, setWeekdays] = useState<number[]>(init.weekdays ?? [0]);
  const [monthDay, setMonthDay] = useState(init.month_day ?? 1);
  const [interval, setIntervalDays] = useState(init.interval_days ?? 2);
  const [runTime, setRunTime] = useState(init.run_time ?? "09:00");
  const [startDate, setStartDate] = useState(init.start_date ?? today());
  const [endDate, setEndDate] = useState(init.end_date ?? "");
  const [timezone, setTimezone] = useState(init.timezone ?? "");
  const [saving, setSaving] = useState(false);

  const schedule: TRecurringPayload = {
    frequency,
    weekdays,
    month_day: monthDay,
    interval_days: interval,
    run_time: runTime,
    start_date: startDate,
    end_date: endDate || null,
    ...(timezone ? { timezone } : {}),
  };
  const previewKey = JSON.stringify(schedule);
  const scheduleValid = frequency !== "weekly" || weekdays.length > 0;
  const { data: preview } = useSWR(
    scheduleValid ? ["recurring-preview", workspaceSlug, projectId, previewKey] : null,
    () => recurringService.preview(workspaceSlug, projectId, schedule),
    { revalidateOnFocus: false, shouldRetryOnError: false }
  );

  const toggleDay = (d: number) =>
    // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
    setWeekdays((list) => (list.includes(d) ? list.filter((x) => x !== d) : [...list, d].sort()));

  const save = async () => {
    setSaving(true);
    try {
      const body: TRecurringPayload = {
        name: name.trim(),
        title: title.trim(),
        type_id: typeId || null,
        priority,
        state_id: stateId || null,
        estimate_point_id: estimateId,
        assignee_ids: assignees,
        label_ids: labelIds,
        add_to_active_sprint: sprint,
        ...schedule,
      };
      if (descriptionDirty) body.description_html = toHtml(description);
      else if (!rule) body.description_html = init.description_html ?? "<p></p>";
      if (rule) await recurringService.update(workspaceSlug, projectId, rule.id, body);
      else await recurringService.create(workspaceSlug, projectId, { ...body, is_enabled: true });
      onSaved();
    } catch (err) {
      setToast({ type: "error", title: "Recurring item not saved", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open
      wide
      title={rule ? "Edit recurring work item" : "New recurring work item"}
      onClose={onClose}
      footer={
        <>
          <Button stretch="auto" variant="secondary" size="md" onClick={onClose} label="Cancel" />
          <Button
            stretch="auto"
            variant="primary"
            size="md"
            onClick={() => void save()}
            disabled={saving || !name.trim() || !title.trim() || !scheduleValid}
            label={saving ? "Saving..." : "Save"}
          />
        </>
      }
    >
      <Field label="Rule name">
        <TextInput value={name} onChange={(e) => setName(e.target.value)} placeholder="Weekly backup check" />
      </Field>

      <div className="flex flex-col gap-3 rounded-md bg-layer-1 p-3">
        <span className="text-12 font-medium text-secondary">The work item that gets created</span>
        <Field label="Title">
          <TextInput value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Check the nightly backups" />
        </Field>
        <Field label="Description">
          <TextArea
            value={description}
            onChange={(e) => {
              setDescription(e.target.value);
              setDescriptionDirty(true);
            }}
          />
        </Field>
        <div className="grid grid-cols-3 gap-2">
          <Field label="Type">
            <SelectInput value={typeId} onChange={(e) => setTypeId(e.target.value)}>
              <option value="">Default</option>
              {(config?.types ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field label="Priority">
            <SelectInput value={priority} onChange={(e) => setPriority(e.target.value)}>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p === "none" ? "No priority" : p[0].toUpperCase() + p.slice(1)}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field label="Status">
            <SelectInput value={stateId} onChange={(e) => setStateId(e.target.value)}>
              <option value="">Project default</option>
              {(states ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </SelectInput>
          </Field>
        </div>
        <Field label="Assignees">
          <SelectInput
            value=""
            onChange={(e) =>
              e.target.value && setAssignees((l) => (l.includes(e.target.value) ? l : [...l, e.target.value]))
            }
          >
            <option value="">Add a person</option>
            {memberIds
              .filter((id) => !assignees.includes(id))
              .map((id) => (
                <option key={id} value={id}>
                  {getUserDetails(id)?.display_name ?? id}
                </option>
              ))}
          </SelectInput>
          {chips(
            assignees,
            (id) => getUserDetails(id)?.display_name ?? id,
            (id) => setAssignees((l) => l.filter((x) => x !== id))
          )}
        </Field>
        <Field label="Labels">
          <SelectInput
            value=""
            onChange={(e) =>
              e.target.value && setLabelIds((l) => (l.includes(e.target.value) ? l : [...l, e.target.value]))
            }
          >
            <option value="">Add a label</option>
            {labels
              .filter((l) => !labelIds.includes(l.id))
              .map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
          </SelectInput>
          {chips(
            labelIds,
            (id) => labels.find((l) => l.id === id)?.name ?? id,
            (id) => setLabelIds((l) => l.filter((x) => x !== id))
          )}
        </Field>
        <div className="flex items-end gap-6">
          <div className="flex flex-col gap-1">
            <span className="text-12 font-medium text-secondary">Estimate</span>
            <EstimateSelect
              value={estimateId}
              onChange={setEstimateId}
              projectId={projectId}
              variant="pill-md"
              placeholder="No estimate"
            />
          </div>
          <Checkbox
            checked={sprint}
            onChange={setSprint}
            label="Add to the current active sprint"
            hint="Skipped when no sprint is running."
          />
        </div>
      </div>

      <div className="flex flex-col gap-3">
        <span className="text-12 font-medium text-secondary">Schedule</span>
        <div className="grid grid-cols-3 gap-2">
          <Field label="Repeat">
            <SelectInput value={frequency} onChange={(e) => setFrequency(e.target.value as TRecurringFrequency)}>
              {FREQUENCIES.map((f) => (
                <option key={f.value} value={f.value}>
                  {f.label}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field label="At">
            <TextInput type="time" value={runTime} onChange={(e) => setRunTime(e.target.value)} />
          </Field>
          <Field label="Timezone">
            <SelectInput value={timezone} onChange={(e) => setTimezone(e.target.value)}>
              <option value="">Workspace default</option>
              {zones.map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </SelectInput>
          </Field>
        </div>
        {frequency === "weekly" && (
          <div className="flex gap-1.5">
            {WEEKDAYS.map((d, i) => (
              <button
                key={d}
                type="button"
                onClick={() => toggleDay(i)}
                className={`h-8 flex-1 rounded-md text-13 ${
                  weekdays.includes(i)
                    ? "bg-accent-primary text-on-color"
                    : "bg-layer-1 text-secondary hover:text-primary"
                }`}
              >
                {d}
              </button>
            ))}
          </div>
        )}
        {frequency === "monthly" && (
          <Field label="Day of the month" hint="Months without that day use their last day, so 31 means the last day.">
            <TextInput
              type="number"
              min={1}
              max={31}
              value={monthDay}
              onChange={(e) => setMonthDay(Math.min(31, Math.max(1, Number(e.target.value) || 1)))}
            />
          </Field>
        )}
        {frequency === "interval" && (
          <Field label="Every how many days">
            <TextInput
              type="number"
              min={1}
              max={365}
              value={interval}
              onChange={(e) => setIntervalDays(Math.min(365, Math.max(1, Number(e.target.value) || 1)))}
            />
          </Field>
        )}
        <div className="grid grid-cols-2 gap-2">
          <Field label="Starts">
            <TextInput type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </Field>
          <Field label="Ends (optional)">
            <TextInput type="date" value={endDate} min={startDate} onChange={(e) => setEndDate(e.target.value)} />
          </Field>
        </div>
        <p className="text-12 text-tertiary">
          {!scheduleValid
            ? "Pick at least one weekday."
            : preview
              ? preview.next_dates.length > 0
                ? `${preview.schedule_text}. Next: ${preview.next_dates
                    .map((d) =>
                      new Date(d.at).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })
                    )
                    .join(", ")}`
                : `${preview.schedule_text}. No upcoming dates.`
              : "Checking the schedule..."}
        </p>
      </div>
    </Modal>
  );
});
