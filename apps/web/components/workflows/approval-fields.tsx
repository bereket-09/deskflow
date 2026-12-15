/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { observer } from "mobx-react";
import { Checkbox, Field, SelectInput, TextInput } from "@/components/support/ui";
import { useMember } from "@/hooks/store/use-member";
import { rolesService } from "@/services/roles.service";
import type { TApprovalConfig } from "@/services/workflows.service";

export const EMPTY_APPROVAL: TApprovalConfig = { required: false, user_ids: [], role_ids: [], admins: false, count: 1 };

type Props = {
  workspaceSlug: string;
  projectId: string;
  value: TApprovalConfig | undefined;
  disabled: boolean;
  onChange: (next: TApprovalConfig) => void;
};

/** "Needs approval" settings of one transition: who may approve, and how many approvals are needed. */
export const ApprovalFields = observer(function ApprovalFields(props: Props) {
  const { workspaceSlug, projectId, value, disabled, onChange } = props;
  const cfg = { ...EMPTY_APPROVAL, ...value };
  const {
    project: { getProjectMemberIds },
    getUserDetails,
  } = useMember();
  const { data: catalog } = useSWR(["roles-catalog", workspaceSlug], () => rolesService.catalog(workspaceSlug), {
    revalidateOnFocus: false,
  });
  const memberIds = getProjectMemberIds(projectId, false) ?? [];
  const patch = (p: Partial<TApprovalConfig>) => onChange({ ...cfg, ...p });
  const nameOf = (id: string) => getUserDetails(id)?.display_name ?? id;

  return (
    <fieldset className="flex flex-col gap-2" disabled={disabled}>
      <legend className="mb-1 text-13 font-semibold text-primary">Approval</legend>
      <Checkbox
        checked={cfg.required}
        label="Needs approval"
        hint="Moving an item this way asks the approvers instead. The status changes once enough of them approve."
        onChange={(v) => patch({ required: v })}
      />
      {cfg.required && (
        <div className="ml-6 flex flex-col gap-3">
          <Checkbox checked={cfg.admins} label="Project admins" onChange={(v) => patch({ admins: v })} />
          <Field label="Specific people">
            <SelectInput
              value=""
              onChange={(e) =>
                e.target.value &&
                !cfg.user_ids.includes(e.target.value) &&
                patch({ user_ids: [...cfg.user_ids, e.target.value] })
              }
            >
              <option value="">Add a person</option>
              {memberIds
                .filter((id) => !cfg.user_ids.includes(id))
                .map((id) => (
                  <option key={id} value={id}>
                    {nameOf(id)}
                  </option>
                ))}
            </SelectInput>
          </Field>
          {(catalog?.roles?.length ?? 0) > 0 && (
            <Field label="Anyone with a role">
              <SelectInput
                value=""
                onChange={(e) =>
                  e.target.value &&
                  !cfg.role_ids.includes(e.target.value) &&
                  patch({ role_ids: [...cfg.role_ids, e.target.value] })
                }
              >
                <option value="">Add a role</option>
                {(catalog?.roles ?? [])
                  .filter((r) => !cfg.role_ids.includes(r.id))
                  .map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
              </SelectInput>
            </Field>
          )}
          {(cfg.user_ids.length > 0 || cfg.role_ids.length > 0) && (
            <div className="flex flex-wrap gap-1.5">
              {cfg.user_ids.map((id) => (
                <button
                  key={id}
                  type="button"
                  className="rounded-full bg-layer-1 px-2 py-0.5 text-12 text-secondary hover:text-primary"
                  onClick={() => patch({ user_ids: cfg.user_ids.filter((x) => x !== id) })}
                >
                  {nameOf(id)} ×
                </button>
              ))}
              {cfg.role_ids.map((id) => (
                <button
                  key={id}
                  type="button"
                  className="rounded-full bg-layer-1 px-2 py-0.5 text-12 text-secondary hover:text-primary"
                  onClick={() => patch({ role_ids: cfg.role_ids.filter((x) => x !== id) })}
                >
                  {catalog?.roles?.find((r) => r.id === id)?.name ?? "Role"} ×
                </button>
              ))}
            </div>
          )}
          <Field label="Approvals needed" hint="With more than one, this many different approvers must agree.">
            <TextInput
              type="number"
              min={1}
              max={20}
              className="max-w-24"
              value={cfg.count}
              onChange={(e) => patch({ count: Math.min(20, Math.max(1, Number(e.target.value) || 1)) })}
            />
          </Field>
        </div>
      )}
    </fieldset>
  );
});
