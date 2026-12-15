/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import { setToast } from "@plane/blocks/toast";
import {
  CheckDoneOutline,
  LayerStackOutline,
  ReleaseTagOutline,
  ServerOutline,
  TextOutline,
  UserOutline,
  WorkflowsPropertyOutline,
} from "@makeplane/propel/icons";
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { getFileURL } from "@plane/utils";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useMember } from "@/hooks/store/use-member";
import type {
  TCustomField,
  TCustomValue,
  TIssueFields,
  TIssueFieldsPatch,
  TProjectConfig,
  TWorkType,
} from "@/services/workitems.service";
import { workItemsService } from "@/services/workitems.service";
import { FieldPicker } from "./field-picker";
import type { TPickerOption } from "./field-picker";
import { useProjectConfig } from "./use-work-types";
import { WorkTypeIcon } from "./work-type-icon";

type Props = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled?: boolean;
  /** Which block of rows to render (Jira order: reporter, then classification, then the rest). Default: all. */
  section?: "reporter" | "classification" | "more";
};

const errorMessage = (err: unknown) => {
  if (err && typeof err === "object") {
    const first = Object.values(err as Record<string, unknown>)[0];
    if (Array.isArray(first)) return String(first[0]);
    if (first) return String(first);
  }
  return "Something went wrong";
};

/** Shared state for one item's Jira fields: SWR cache + optimistic patch with rollback. */
export function useIssueFields(workspaceSlug: string, projectId: string, issueId: string) {
  const key = ["issue-fields", workspaceSlug, projectId, issueId];
  const swr = useSWR(key, () => workItemsService.issueFields(workspaceSlug, projectId, issueId), {
    revalidateOnFocus: false,
  });
  const {
    issue: { getIssueById },
    rootIssueStore,
  } = useIssueDetail();

  const save = async (patch: TIssueFieldsPatch) => {
    const previous = swr.data;
    if (previous)
      void swr.mutate({ ...previous, ...patch } as TIssueFields, {
        revalidate: false,
      });
    try {
      const next = await workItemsService.updateIssueFields(workspaceSlug, projectId, issueId, patch);
      void swr.mutate(next, { revalidate: false });
      // Keep the type icon in lists and boards in step
      if ("type_id" in patch && getIssueById(issueId))
        rootIssueStore.issues.updateIssue(issueId, { type_id: next.type_id });
      return next;
    } catch (err) {
      if (previous) void swr.mutate(previous, { revalidate: false });
      setToast({
        type: "error",
        title: "Could not save",
        message: errorMessage(err),
      });
      return undefined;
    }
  };
  return { ...swr, save };
}

const LEVEL_LABEL: Record<string, string> = {
  "1": "Epic level",
  "0": "Standard",
  "-1": "Sub-task level",
};

/** Which types the item may switch to, following Epic → Story/Task/Bug → Sub-task. */
function typeOptions(types: TWorkType[], parentType: TWorkType | undefined, hasParent: boolean): TPickerOption[] {
  return types.map((t) => {
    let reason: string | undefined;
    if (t.level >= 1 && hasParent) reason = "Remove the parent first: an epic has no parent";
    else if (t.level <= -1 && !hasParent) reason = "Set a parent story, task or bug first";
    else if (t.level <= -1 && parentType && (parentType.is_epic || parentType.level <= -1))
      reason = "A sub-task's parent must be a story, task or bug";
    else if (t.level === 0 && parentType && !parentType.is_epic)
      reason = "Under a story, task or bug an item can only be a sub-task";
    return {
      id: t.id,
      label: t.name,
      hint: LEVEL_LABEL[String(t.level)],
      icon: <WorkTypeIcon icon={t.icon} color={t.color} name={t.name} />,
      disabledReason: reason,
    };
  });
}

/** Jira's type button, shown next to the status. */
export const WorkTypeSelect = observer(function WorkTypeSelect(props: Props) {
  const { workspaceSlug, projectId, issueId, disabled } = props;
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  const { data: fields, save } = useIssueFields(workspaceSlug, projectId, issueId);
  const {
    issue: { getIssueById },
  } = useIssueDetail();
  const issue = getIssueById(issueId);
  const parent = issue?.parent_id ? getIssueById(issue.parent_id) : undefined;
  const types = config?.types ?? [];
  const parentType = types.find((t) => t.id === parent?.type_id);
  const current = types.find((t) => t.id === (fields?.type_id ?? issue?.type_id));

  return (
    <FieldPicker
      ariaLabel="Work type"
      className="w-auto"
      options={typeOptions(types, parentType, !!issue?.parent_id)}
      value={current ? [current.id] : []}
      disabled={disabled}
      placeholder="Type"
      onChange={(next) => next[0] && next[0] !== current?.id && void save({ type_id: next[0] })}
      renderValue={() =>
        current && (
          <span className="flex items-center gap-1.5 text-primary">
            <WorkTypeIcon icon={current.icon} color={current.color} name={current.name} />
            <span className="text-body-xs-medium">{current.name}</span>
          </span>
        )
      }
    />
  );
});

function releaseOptions(config?: TProjectConfig): TPickerOption[] {
  return (config?.versions ?? [])
    .filter((v) => v.status !== "archived")
    .map((v) => ({
      id: v.id,
      label: v.name,
      hint: v.status === "released" ? "Released" : (v.release_date ?? undefined),
    }));
}

type RowProps = {
  label: string;
  icon?: React.FC<{ className?: string }>;
  children: React.ReactNode;
};
function Row({ label, icon = TextOutline, children }: RowProps) {
  return (
    <SidebarPropertyListItem icon={icon} label={label}>
      {children}
    </SidebarPropertyListItem>
  );
}

/** Reporter, releases, components, resolution, environment and custom fields for the Details card. */
export const JiraFieldRows = observer(function JiraFieldRows(props: Props) {
  const { workspaceSlug, projectId, issueId, disabled, section } = props;
  const show = (name: NonNullable<Props["section"]>) => !section || section === name;
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  const { data: fields, save } = useIssueFields(workspaceSlug, projectId, issueId);
  const {
    getUserDetails,
    project: { getProjectMemberIds },
  } = useMember();
  const {
    issue: { getIssueById },
  } = useIssueDetail();
  const issue = getIssueById(issueId);

  if (!config || !fields) return null;

  const releases = releaseOptions(config);
  const components: TPickerOption[] = config.components.map((c) => ({
    id: c.id,
    label: c.name,
  }));
  const people: TPickerOption[] = (getProjectMemberIds(projectId, false) ?? [])
    .map((id) => getUserDetails(id))
    .filter((u): u is NonNullable<typeof u> => !!u)
    .map((u) => ({
      id: u.id,
      label: u.display_name,
      icon: (
        <Avatar
          size="xs"
          src={getFileURL(u.avatar_url ?? "")}
          alt={u.display_name}
          fallback={(u.display_name || "?").slice(0, 1).toUpperCase()}
        />
      ),
    }));
  const customFields = config.custom_fields.filter(
    (f) => f.is_active && (f.type_ids.length === 0 || (issue?.type_id && f.type_ids.includes(issue.type_id)))
  );

  return (
    <>
      {show("reporter") && (
        <Row label="Reporter" icon={UserOutline}>
          <FieldPicker
            ariaLabel="Reporter"
            options={people}
            value={fields.reporter_id ? [fields.reporter_id] : []}
            disabled={disabled}
            onChange={(next) => next[0] && void save({ reporter_id: next[0] })}
            renderValue={(sel) => (
              <span className="flex items-center gap-2 text-primary">
                {sel[0].icon}
                {sel[0].label}
              </span>
            )}
          />
        </Row>
      )}
      {show("classification") && (releases.length > 0 || config.versions.length > 0) ? (
        <>
          <Row label="Fix versions" icon={ReleaseTagOutline}>
            <FieldPicker
              ariaLabel="Fix versions"
              multiple
              options={releases}
              value={fields.fix_version_ids}
              disabled={disabled}
              onChange={(next) => void save({ fix_version_ids: next })}
            />
          </Row>
          <Row label="Affects versions" icon={ReleaseTagOutline}>
            <FieldPicker
              ariaLabel="Affects versions"
              multiple
              options={releases}
              value={fields.affects_version_ids}
              disabled={disabled}
              onChange={(next) => void save({ affects_version_ids: next })}
            />
          </Row>
        </>
      ) : null}
      {show("classification") && components.length > 0 && (
        <Row label="Components" icon={LayerStackOutline}>
          <FieldPicker
            ariaLabel="Components"
            multiple
            options={components}
            value={fields.component_ids}
            disabled={disabled}
            onChange={(next) => void save({ component_ids: next })}
          />
        </Row>
      )}
      {show("more") && (
        <>
          <Row label="Resolution" icon={CheckDoneOutline}>
            <FieldPicker
              ariaLabel="Resolution"
              options={config.resolutions.map((r) => ({ id: r, label: r }))}
              value={fields.resolution ? [fields.resolution] : []}
              placeholder="Unresolved"
              disabled={disabled}
              onChange={(next) => void save({ resolution: next[0] ?? "" })}
            />
          </Row>
          <Row label="Environment" icon={ServerOutline}>
            <InlineText
              value={fields.environment}
              disabled={disabled}
              placeholder="None"
              multiline
              onSave={(v) => void save({ environment: v })}
            />
          </Row>
          {customFields.map((f) => (
            <Row key={f.id} label={f.name} icon={WorkflowsPropertyOutline}>
              <CustomFieldInput
                field={f}
                value={fields.custom[f.id] ?? null}
                people={people}
                disabled={disabled}
                onSave={(v) => void save({ custom: { [f.id]: v } })}
              />
            </Row>
          ))}
        </>
      )}
    </>
  );
});

function InlineText(props: {
  value: string;
  onSave: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
  multiline?: boolean;
  inputType?: string;
}) {
  const { value, onSave, disabled, placeholder = "None", multiline, inputType = "text" } = props;
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);

  const commit = () => {
    setEditing(false);
    if (draft !== value) onSave(draft);
  };

  if (!editing)
    return (
      <button
        type="button"
        disabled={disabled}
        onClick={() => setEditing(true)}
        className="w-full rounded-md px-2 py-1.5 text-left text-body-xs-regular whitespace-pre-wrap hover:bg-layer-1 disabled:hover:bg-transparent"
      >
        {value ? <span className="text-primary">{value}</span> : <span className="text-tertiary">{placeholder}</span>}
      </button>
    );
  const shared = {
    autoFocus: true,
    value: draft,
    onBlur: commit,
    className:
      "w-full rounded-md border border-accent-strong bg-surface-1 px-2 py-1 text-body-xs-regular text-primary outline-none",
  };
  return multiline ? (
    <textarea
      {...shared}
      rows={3}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          setDraft(value);
          setEditing(false);
        } else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) commit();
      }}
    />
  ) : (
    <input
      {...shared}
      type={inputType}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          setDraft(value);
          setEditing(false);
        } else if (e.key === "Enter") commit();
      }}
    />
  );
}

function CustomFieldInput(props: {
  field: TCustomField;
  value: TCustomValue;
  people: TPickerOption[];
  disabled?: boolean;
  onSave: (value: TCustomValue) => void;
}) {
  const { field, value, people, disabled, onSave } = props;
  const options: TPickerOption[] = field.options.map((o) => ({
    id: o.id,
    label: o.label,
    icon: o.color ? <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: o.color }} /> : undefined,
  }));
  switch (field.field_type) {
    case "select":
      return (
        <FieldPicker
          ariaLabel={field.name}
          options={options}
          value={value ? [String(value)] : []}
          disabled={disabled}
          onChange={(next) => onSave(next[0] ?? null)}
        />
      );
    case "multi_select":
      return (
        <FieldPicker
          ariaLabel={field.name}
          multiple
          options={options}
          value={Array.isArray(value) ? value : []}
          disabled={disabled}
          onChange={(next) => onSave(next)}
        />
      );
    case "user":
      return (
        <FieldPicker
          ariaLabel={field.name}
          options={people}
          value={value ? [String(value)] : []}
          disabled={disabled}
          onChange={(next) => onSave(next[0] ?? null)}
        />
      );
    case "checkbox":
      return (
        <label className="flex h-8 items-center px-2">
          <input
            type="checkbox"
            checked={value === true}
            disabled={disabled}
            onChange={(e) => onSave(e.target.checked)}
            aria-label={field.name}
            className="size-4"
          />
        </label>
      );
    case "date":
      return (
        <InlineText
          value={value ? String(value) : ""}
          inputType="date"
          disabled={disabled}
          onSave={(v) => onSave(v || null)}
        />
      );
    case "number":
      return (
        <InlineText
          value={value === null || value === undefined ? "" : String(value)}
          inputType="number"
          disabled={disabled}
          onSave={(v) => onSave(v === "" ? null : v)}
        />
      );
    case "url":
      return value && !disabled ? (
        <div className="flex items-center gap-2 px-2 py-1.5 text-body-xs-regular">
          <a
            href={String(value)}
            target="_blank"
            rel="noopener noreferrer"
            className="truncate text-accent-primary hover:underline"
          >
            {String(value)}
          </a>
          <button type="button" className="text-11 text-tertiary hover:text-primary" onClick={() => onSave(null)}>
            Clear
          </button>
        </div>
      ) : (
        <InlineText
          value={value ? String(value) : ""}
          inputType="url"
          disabled={disabled}
          onSave={(v) => onSave(v || null)}
        />
      );
    default:
      return (
        <InlineText
          value={value ? String(value) : ""}
          multiline={field.field_type === "paragraph"}
          disabled={disabled}
          onSave={(v) => onSave(v || null)}
        />
      );
  }
}
