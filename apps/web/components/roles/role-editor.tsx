/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
// services
import { rolesService } from "@/services/roles.service";
import type { TCustomRole, TFieldMode, TRoleCatalog } from "@/services/roles.service";

type Props = {
  workspaceSlug: string;
  catalog: TRoleCatalog;
  /** The role being edited, or null to create a new one. */
  role: TCustomRole | null;
  onSaved: (role: TCustomRole) => void;
  onDeleted: () => void;
  onCancel: () => void;
};

const field =
  "h-8 w-full rounded-md border border-subtle bg-surface-1 px-2 text-body-xs-regular text-primary outline-none focus:border-accent-strong";

const errorText = (err: unknown) => (err as { error?: string })?.error ?? "Please try again.";

export const RoleEditor = observer(function RoleEditor(props: Props) {
  const { workspaceSlug, catalog, role, onSaved, onDeleted, onCancel } = props;
  const [name, setName] = useState(role?.name ?? "");
  const [description, setDescription] = useState(role?.description ?? "");
  const [baseRole, setBaseRole] = useState<15 | 5>(role?.base_role ?? 15);
  const [permissions, setPermissions] = useState<string[]>(role?.permissions ?? []);
  const [fieldRules, setFieldRules] = useState<Record<string, TFieldMode>>(role?.field_rules ?? {});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setName(role?.name ?? "");
    setDescription(role?.description ?? "");
    setBaseRole(role?.base_role ?? 15);
    setPermissions(role?.permissions ?? []);
    setFieldRules(role?.field_rules ?? {});
  }, [role]);

  const { data: detail } = useSWR(role ? ["ROLE_DETAIL", workspaceSlug, role.id, role.member_count] : null, () =>
    rolesService.detail(workspaceSlug, role!.id)
  );

  const toggle = (key: string) =>
    setPermissions((cur) => (cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key]));

  const save = async () => {
    setSaving(true);
    try {
      const payload = { name, description, base_role: baseRole, permissions, field_rules: fieldRules };
      const saved = role
        ? await rolesService.update(workspaceSlug, role.id, payload)
        : await rolesService.create(workspaceSlug, payload);
      onSaved(saved);
    } catch (err) {
      setToast({ type: "error", title: "Couldn't save the role", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!role) return;
    const holders = role.member_count;
    const ok = window.confirm(
      holders > 0
        ? `Delete "${role.name}"? ${holders} ${holders === 1 ? "person goes" : "people go"} back to their normal Plane role.`
        : `Delete "${role.name}"?`
    );
    if (!ok) return;
    try {
      await rolesService.remove(workspaceSlug, role.id);
      onDeleted();
    } catch (err) {
      setToast({ type: "error", title: "Couldn't delete the role", message: errorText(err) });
    }
  };

  return (
    <div className="flex flex-col gap-5 py-4">
      <div className="grid max-w-2xl grid-cols-[1fr_200px] gap-3">
        <label className="flex flex-col gap-1 text-body-xs-medium text-secondary">
          Name
          <input className={field} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-body-xs-medium text-secondary">
          Works like
          <select
            className={field}
            value={baseRole}
            disabled={!!role && role.member_count > 0}
            title={role && role.member_count > 0 ? "Remove the role from its members to change this" : undefined}
            onChange={(e) => setBaseRole(Number(e.target.value) as 15 | 5)}
          >
            <option value={15}>Member</option>
            <option value={5}>Guest</option>
          </select>
        </label>
        <label className="col-span-2 flex flex-col gap-1 text-body-xs-medium text-secondary">
          Description
          <input
            className={field}
            value={description}
            maxLength={300}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
      </div>

      <div className="flex max-w-2xl flex-col">
        <div className="pb-1 text-body-xs-medium text-secondary">Permissions</div>
        {catalog.permissions.map((p) => (
          // oxlint-disable-next-line jsx_a11y/label-has-associated-control -- label wraps its checkbox and text spans (nested association)
          <label
            key={p.key}
            className="flex cursor-pointer items-start gap-3 border-b border-subtle py-2 last:border-0"
          >
            <input
              type="checkbox"
              className="mt-0.5"
              checked={permissions.includes(p.key)}
              onChange={() => toggle(p.key)}
            />
            <span className="flex flex-col">
              <span className="text-body-xs-medium text-primary">{p.label}</span>
              <span className="text-body-xs-regular text-tertiary">{p.description}</span>
            </span>
          </label>
        ))}
      </div>

      <div className="flex max-w-2xl flex-col" data-testid="role-field-rules">
        <div className="text-body-xs-medium text-secondary">Restricted fields</div>
        <div className="pb-1 text-body-xs-regular text-tertiary">
          Read-only fields are shown but cannot be changed. Hidden fields are left out everywhere.
        </div>
        {(catalog.fields ?? []).map((f) => (
          <div key={f.key} className="flex items-center justify-between border-b border-subtle py-1.5 last:border-0">
            <span className="text-body-xs-medium text-primary">{f.label}</span>
            <select
              className="h-7 rounded-md border border-subtle bg-surface-1 px-2 text-body-xs-regular text-primary"
              value={fieldRules[f.key] ?? ""}
              onChange={(e) =>
                setFieldRules((cur) => {
                  const next = { ...cur };
                  if (e.target.value) next[f.key] = e.target.value as TFieldMode;
                  else delete next[f.key];
                  return next;
                })
              }
            >
              <option value="">Editable</option>
              <option value="readonly">Read-only</option>
              <option value="hidden">Hidden</option>
            </select>
          </div>
        ))}
      </div>

      {role && (
        <div className="flex max-w-2xl flex-col">
          <div className="pb-1 text-body-xs-medium text-secondary">People with this role</div>
          {!detail ? null : detail.members.length === 0 ? (
            <div className="text-body-xs-regular text-tertiary">
              No one yet. Give it to a person from a project&apos;s members settings.
            </div>
          ) : (
            detail.members.map((m) => (
              <div
                key={`${m.project_id}-${m.user_id}`}
                className="flex items-center gap-3 border-b border-subtle py-1.5 text-body-xs-regular last:border-0"
              >
                <span className="min-w-0 flex-1 truncate text-primary">{m.display_name}</span>
                <span className="truncate text-tertiary">{m.email}</span>
                <span className="w-20 shrink-0 text-right text-tertiary">{m.project_identifier}</span>
              </div>
            ))
          )}
        </div>
      )}

      <div className="flex items-center gap-2">
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          label="Save"
          onClick={save}
          disabled={saving || !name.trim()}
        />
        <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onCancel} />
        <span className="flex-1" />
        {role && <Button variant="secondary" size="md" stretch="auto" label="Delete role" onClick={remove} />}
      </div>
    </div>
  );
});
