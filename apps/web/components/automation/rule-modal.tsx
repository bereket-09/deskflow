/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { JqlEditor } from "@/components/jql/jql-editor";
import { Field, Modal, SelectInput, TextArea, TextInput, errorText } from "@/components/support/ui";
import { useProjectConfig } from "@/components/work-types/use-work-types";
import { useLabel } from "@/hooks/store/use-label";
import { useMember } from "@/hooks/store/use-member";
import type { TAutomationAction, TAutomationRule, TAutomationTrigger } from "@/services/automation.service";
import { automationService } from "@/services/automation.service";
import { jqlService } from "@/services/jql.service";
import { slackService } from "@/services/slack.service";
import { workflowsService } from "@/services/workflows.service";

type Props = {
  workspaceSlug: string;
  projectId: string;
  rule: TAutomationRule | null;
  onClose: () => void;
  onSaved: () => void;
};

export const TRIGGERS: { value: TAutomationTrigger; label: string; hint: string }[] = [
  { value: "item_created", label: "Work item created", hint: "Runs when someone creates an item." },
  { value: "field_changed", label: "Field value changed", hint: "Runs when a field changes." },
  { value: "status_transitioned", label: "Status transitioned", hint: "Runs when an item moves to another status." },
  { value: "comment_added", label: "Comment added", hint: "Runs when someone comments." },
  { value: "scheduled", label: "Scheduled", hint: "Runs on a schedule for every item the condition finds." },
];

export const ACTIONS: { value: string; label: string }[] = [
  { value: "set_field", label: "Set a field" },
  { value: "assign", label: "Assign" },
  { value: "transition", label: "Move to status" },
  { value: "comment", label: "Add comment" },
  { value: "add_label", label: "Add label" },
  { value: "notify", label: "Notify people" },
  { value: "create_subitem", label: "Create sub-item" },
  { value: "slack", label: "Send to Slack" },
];

const FIELD_NAMES = [
  { value: "", label: "Any field" },
  { value: "priority", label: "Priority" },
  { value: "state", label: "Status" },
  { value: "assignees", label: "Assignee" },
  { value: "labels", label: "Labels" },
  { value: "name", label: "Summary" },
  { value: "target_date", label: "Due date" },
  { value: "start_date", label: "Start date" },
];

const PRIORITIES = ["none", "urgent", "high", "medium", "low"];
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

type TAction = TAutomationAction & { key: number };
let counter = 0;
const blank = (type: string): TAction => ({ type, key: ++counter });

const str = (v: unknown) => (typeof v === "string" || typeof v === "number" ? String(v) : "");

export const RuleModal = observer(function RuleModal({ workspaceSlug, projectId, rule, onClose, onSaved }: Props) {
  const { getProjectLabels } = useLabel();
  const {
    project: { getProjectMemberIds },
    getUserDetails,
  } = useMember();
  const { data: states } = useSWR(["wf-states", workspaceSlug, projectId], () =>
    workflowsService.getProjectStates(workspaceSlug, projectId)
  );
  const { data: hooks } = useSWR(["slack-hooks", workspaceSlug, projectId], () =>
    slackService.listHooks(workspaceSlug, projectId)
  );
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  const { data: jqlFields } = useSWR(["jql-fields", workspaceSlug], () => jqlService.fields(workspaceSlug), {
    revalidateOnFocus: false,
  });
  const labels = getProjectLabels(projectId) ?? [];
  const memberIds = getProjectMemberIds(projectId, false) ?? [];

  const [name, setName] = useState(rule?.name ?? "");
  const [trigger, setTrigger] = useState<TAutomationTrigger>(rule?.trigger ?? "item_created");
  const [cfg, setCfg] = useState<Record<string, unknown>>(rule?.trigger_config ?? {});
  const [jql, setJql] = useState(rule?.jql ?? "");
  const [actions, setActions] = useState<TAction[]>(
    rule?.actions.map((a) => ({ ...a, key: ++counter })) ?? [blank("comment")]
  );
  const [saving, setSaving] = useState(false);

  const patchAction = (key: number, patch: Record<string, unknown>) =>
    setActions((list) => list.map((a) => (a.key === key ? { ...a, ...patch } : a)));
  const set = (k: string, v: unknown) => setCfg((c) => ({ ...c, [k]: v }));

  const save = async () => {
    setSaving(true);
    try {
      const body = {
        name: name.trim(),
        trigger,
        trigger_config: cfg,
        jql,
        actions: actions.map(({ key: _key, ...a }) => a),
      };
      if (rule) await automationService.updateRule(workspaceSlug, projectId, rule.id, body);
      else await automationService.createRule(workspaceSlug, projectId, { ...body, is_enabled: true });
      onSaved();
    } catch (err) {
      setToast({ type: "error", title: "Rule not saved", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  const userSelect = (value: unknown, onChange: (v: string) => void) => (
    <SelectInput value={str(value)} onChange={(e) => onChange(e.target.value)}>
      <option value="">Pick a person</option>
      {memberIds.map((id) => (
        <option key={id} value={id}>
          {getUserDetails(id)?.display_name ?? id}
        </option>
      ))}
    </SelectInput>
  );

  const renderAction = (a: TAction) => {
    const p = (patch: Record<string, unknown>) => patchAction(a.key, patch);
    switch (a.type) {
      case "set_field": {
        const customs = (config?.custom_fields ?? []).filter((f) => f.is_active);
        const field = str(a.field);
        const custom = customs.find((f) => `custom:${f.id}` === field);
        return (
          <div className="grid grid-cols-2 gap-2">
            <SelectInput value={field} onChange={(e) => p({ field: e.target.value, value: "" })}>
              <option value="">Pick a field</option>
              <option value="priority">Priority</option>
              <option value="target_date">Due date</option>
              <option value="start_date">Start date</option>
              <option value="name">Summary</option>
              {customs.map((f) => (
                <option key={f.id} value={`custom:${f.id}`}>
                  {f.name}
                </option>
              ))}
            </SelectInput>
            {field === "priority" ? (
              <SelectInput value={str(a.value)} onChange={(e) => p({ value: e.target.value })}>
                <option value="">Pick a value</option>
                {PRIORITIES.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </SelectInput>
            ) : custom?.field_type === "select" ? (
              <SelectInput value={str(a.value)} onChange={(e) => p({ value: e.target.value })}>
                <option value="">Pick a value</option>
                {custom.options.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.label}
                  </option>
                ))}
              </SelectInput>
            ) : (
              <TextInput
                type={
                  field.endsWith("_date") || custom?.field_type === "date"
                    ? "date"
                    : custom?.field_type === "number"
                      ? "number"
                      : "text"
                }
                value={str(a.value)}
                onChange={(e) => p({ value: e.target.value })}
                placeholder="Value"
              />
            )}
          </div>
        );
      }
      case "assign":
        return (
          <div className="grid grid-cols-2 gap-2">
            <SelectInput value={str(a.to)} onChange={(e) => p({ to: e.target.value })}>
              <option value="">Assign to</option>
              <option value="user">A person</option>
              <option value="reporter">The reporter</option>
              <option value="unassigned">Nobody</option>
            </SelectInput>
            {a.to === "user" && userSelect(a.user_id, (v) => p({ user_id: v }))}
          </div>
        );
      case "transition":
        return (
          <SelectInput value={str(a.state_id)} onChange={(e) => p({ state_id: e.target.value })}>
            <option value="">Pick a status</option>
            {(states ?? []).map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </SelectInput>
        );
      case "comment":
        return (
          <TextArea
            value={str(a.body)}
            onChange={(e) => p({ body: e.target.value })}
            placeholder="Comment text. Use {{issue.key}}, {{issue.name}}, {{issue.state}}, {{issue.assignee}}."
          />
        );
      case "add_label":
        return (
          <SelectInput value={str(a.label_id)} onChange={(e) => p({ label_id: e.target.value })}>
            <option value="">Pick a label</option>
            {labels.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </SelectInput>
        );
      case "notify": {
        const to = (Array.isArray(a.to) ? a.to : []) as string[];
        const flip = (v: string) => p({ to: to.includes(v) ? to.filter((x) => x !== v) : [...to, v] });
        return (
          <div className="flex flex-col gap-2">
            <div className="flex gap-4 text-13 text-secondary">
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={to.includes("assignees")} onChange={() => flip("assignees")} />{" "}
                Assignees
              </label>
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={to.includes("reporter")} onChange={() => flip("reporter")} /> Reporter
              </label>
            </div>
            <TextInput value={str(a.message)} onChange={(e) => p({ message: e.target.value })} placeholder="Message" />
          </div>
        );
      }
      case "create_subitem":
        return (
          <div className="grid grid-cols-[1fr_8rem] gap-2">
            <TextInput
              value={str(a.title)}
              onChange={(e) => p({ title: e.target.value })}
              placeholder="Sub-item title"
            />
            <SelectInput value={str(a.priority) || "none"} onChange={(e) => p({ priority: e.target.value })}>
              {PRIORITIES.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </SelectInput>
          </div>
        );
      case "slack":
        return (
          <div className="flex flex-col gap-2">
            <SelectInput value={str(a.hook_id)} onChange={(e) => p({ hook_id: e.target.value })}>
              <option value="">Pick a Slack channel</option>
              {(hooks ?? []).map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </SelectInput>
            <TextInput value={str(a.text)} onChange={(e) => p({ text: e.target.value })} placeholder="Message" />
          </div>
        );
      default:
        return null;
    }
  };

  return (
    <Modal
      open
      wide
      title={rule ? "Edit rule" : "New automation rule"}
      onClose={onClose}
      footer={
        <>
          <Button size="md" stretch="auto" variant="secondary" onClick={onClose} label="Cancel" />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            onClick={save}
            disabled={saving || !name.trim() || actions.length === 0}
            label={saving ? "Saving" : "Save rule"}
          />
        </>
      }
    >
      <Field label="Rule name">
        <TextInput
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Escalate urgent bugs"
          // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
          autoFocus
        />
      </Field>

      <Field label="When" hint={TRIGGERS.find((t) => t.value === trigger)?.hint}>
        <SelectInput
          value={trigger}
          onChange={(e) => {
            setTrigger(e.target.value as TAutomationTrigger);
            setCfg({});
          }}
        >
          {TRIGGERS.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </SelectInput>
      </Field>
      {trigger === "field_changed" && (
        <Field label="Field">
          <SelectInput value={str(cfg.field)} onChange={(e) => set("field", e.target.value)}>
            {FIELD_NAMES.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </SelectInput>
        </Field>
      )}
      {trigger === "field_changed" && ["assignee", "assignees"].includes(str(cfg.field)) && (
        <Field label="Only when">
          <SelectInput value={str(cfg.assignee_is)} onChange={(e) => set("assignee_is", e.target.value || undefined)}>
            <option value="">Anyone is assigned</option>
            <option value="customer">A customer is assigned</option>
          </SelectInput>
        </Field>
      )}
      {trigger === "comment_added" && (
        <Field label="Comment by">
          <SelectInput value={str(cfg.author_is)} onChange={(e) => set("author_is", e.target.value || undefined)}>
            <option value="">Anyone</option>
            <option value="customer">A customer</option>
          </SelectInput>
        </Field>
      )}
      {trigger === "status_transitioned" && (
        <div className="grid grid-cols-2 gap-2">
          {(["from_state_id", "to_state_id"] as const).map((k) => (
            <Field key={k} label={k === "from_state_id" ? "From" : "To"}>
              <SelectInput value={str(cfg[k])} onChange={(e) => set(k, e.target.value)}>
                <option value="">Any status</option>
                {(states ?? []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </SelectInput>
            </Field>
          ))}
        </div>
      )}
      {trigger === "scheduled" && (
        <div className="grid grid-cols-3 gap-2">
          <Field label="Repeat">
            <SelectInput value={str(cfg.every) || "day"} onChange={(e) => set("every", e.target.value)}>
              <option value="hour">Every hour</option>
              <option value="day">Every day</option>
              <option value="week">Every week</option>
            </SelectInput>
          </Field>
          {(str(cfg.every) || "day") !== "hour" && (
            <Field label="At (server hour, UTC)">
              <TextInput
                type="number"
                min={0}
                max={23}
                value={str(cfg.at_hour) || "9"}
                onChange={(e) => set("at_hour", Number(e.target.value))}
              />
            </Field>
          )}
          {str(cfg.every) === "week" && (
            <Field label="On">
              <SelectInput value={str(cfg.weekday) || "0"} onChange={(e) => set("weekday", Number(e.target.value))}>
                {WEEKDAYS.map((d, i) => (
                  <option key={d} value={i}>
                    {d}
                  </option>
                ))}
              </SelectInput>
            </Field>
          )}
        </div>
      )}

      <Field
        label={trigger === "scheduled" ? "Items to act on (JQL)" : "Only if the item matches (JQL, optional)"}
        hint='For example: priority = urgent AND labels = "customer"'
      >
        <JqlEditor
          workspaceSlug={workspaceSlug}
          value={jql}
          onChange={setJql}
          onSubmit={() => undefined}
          fields={jqlFields?.fields ?? []}
          placeholder="Leave empty to match every item"
        />
      </Field>

      <div className="flex flex-col gap-2">
        <span className="text-12 font-medium text-secondary">Then</span>
        {actions.map((a, index) => (
          <div key={a.key} className="flex flex-col gap-2 rounded-md bg-layer-1 p-3">
            <div className="flex items-center gap-2">
              <SelectInput
                value={a.type}
                className="max-w-52"
                onChange={(e) => setActions((l) => l.map((x) => (x.key === a.key ? blank(e.target.value) : x)))}
              >
                {ACTIONS.map((x) => (
                  <option key={x.value} value={x.value}>
                    {x.label}
                  </option>
                ))}
              </SelectInput>
              <span className="flex-1 text-12 text-tertiary">Step {index + 1}</span>
              <Button
                stretch="auto"
                variant="ghost"
                size="sm"
                onClick={() => setActions((l) => l.filter((x) => x.key !== a.key))}
                label="Remove"
              />
            </div>
            {renderAction(a)}
          </div>
        ))}
        <div>
          <Button
            stretch="auto"
            variant="secondary"
            size="sm"
            onClick={() => setActions((l) => [...l, blank("comment")])}
            label="Add action"
          />
        </div>
      </div>
    </Modal>
  );
});
