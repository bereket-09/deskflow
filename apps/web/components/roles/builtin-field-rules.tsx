/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
// services
import { rolesService } from "@/services/roles.service";
import type { TFieldMode, TRoleCatalog } from "@/services/roles.service";

type Props = {
  workspaceSlug: string;
  catalog: TRoleCatalog;
  /** 15 = Member, 5 = Guest */
  baseRole: number;
  onSaved: () => void | Promise<void>;
  onCancel: () => void;
};

/**
 * Field rules for a built-in role (Member or Guest), for the whole workspace: the same Read-only / Hidden choices a custom
 * role has. People holding a custom role follow that role instead; Admins are never restricted.
 */
export const BuiltinFieldRules = observer(function BuiltinFieldRules(props: Props) {
  const { workspaceSlug, catalog, baseRole, onSaved, onCancel } = props;
  const [rules, setRules] = useState<Record<string, TFieldMode>>(catalog.builtin_field_rules?.[String(baseRole)] ?? {});
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      await rolesService.setBuiltinFieldRules(workspaceSlug, baseRole, rules);
      await onSaved();
    } catch (err) {
      setToast({ type: "error", title: "Couldn't save", message: (err as { error?: string })?.error ?? "Try again." });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex max-w-2xl flex-col gap-2 pb-3" data-testid="builtin-field-rules">
      <div className="text-body-xs-regular text-tertiary">
        Applies to everyone with the built-in {baseRole === 5 ? "Guest" : "Member"} role in every project. Read-only
        fields are shown but cannot be changed; hidden fields are left out everywhere. A custom role replaces these
        rules for its holders.
      </div>
      {catalog.fields.map((f) => (
        <div key={f.key} className="flex items-center justify-between border-b border-subtle py-1.5 last:border-0">
          <span className="text-body-xs-medium text-primary">{f.label}</span>
          <select
            className="h-7 rounded-md border border-subtle bg-surface-1 px-2 text-body-xs-regular text-primary"
            value={rules[f.key] ?? ""}
            onChange={(e) =>
              setRules((cur) => {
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
      <div className="flex gap-2 pt-1">
        <Button variant="primary" size="md" stretch="auto" label="Save" onClick={save} disabled={saving} />
        <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onCancel} />
      </div>
    </div>
  );
});
