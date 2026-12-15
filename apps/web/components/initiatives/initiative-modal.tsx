/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { Field, Modal, SelectInput, TextArea, TextInput, errorText } from "@/components/support/ui";
import { useMember } from "@/hooks/store/use-member";
import { initiativesService } from "@/services/initiatives.service";
import type { TInitiativeDetail, TInitiativeStatus } from "@/services/initiatives.service";
import { STATUS_LABEL } from "./common";

type Props = {
  workspaceSlug: string;
  open: boolean;
  onClose: () => void;
  onSaved: (initiative: TInitiativeDetail) => void;
  /** Edit an existing initiative instead of creating one. */
  initiative?: TInitiativeDetail;
};

export const InitiativeModal = observer(function InitiativeModal({
  workspaceSlug,
  open,
  onClose,
  onSaved,
  initiative,
}: Props) {
  const { getUserDetails, workspace } = useMember();
  // leads are staff: guests (customers, role 5) are left out; the API refuses them too
  const memberIds = workspace
    .getWorkspaceMemberIds(workspaceSlug)
    .filter((id) => (workspace.getWorkspaceMemberDetails(id)?.role ?? 0) >= 15);
  const [name, setName] = useState(initiative?.name ?? "");
  const [description, setDescription] = useState(initiative?.description ?? "");
  const [status, setStatus] = useState<TInitiativeStatus>(initiative?.status ?? "planned");
  const [lead, setLead] = useState(initiative?.lead ?? "");
  const [start, setStart] = useState(initiative?.start_date ?? "");
  const [target, setTarget] = useState(initiative?.target_date ?? "");
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    try {
      const body = {
        name,
        description,
        status,
        lead: lead || null,
        start_date: start || null,
        target_date: target || null,
      };
      const saved = initiative
        ? await initiativesService.update(workspaceSlug, initiative.id, body)
        : await initiativesService.create(workspaceSlug, body);
      onSaved(saved);
      onClose();
    } catch (err) {
      setToast({ type: "error", title: "Could not save the initiative", message: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title={initiative ? "Edit initiative" : "Create initiative"}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label={initiative ? "Save" : "Create"}
            disabled={!name.trim()}
            loading={busy}
            onClick={save}
          />
        </>
      }
    >
      <Field label="Name">
        <TextInput
          // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Customer portal launch"
        />
      </Field>
      <Field label="Description">
        <TextArea value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Status">
          <SelectInput value={status} onChange={(e) => setStatus(e.target.value as TInitiativeStatus)}>
            {(Object.keys(STATUS_LABEL) as TInitiativeStatus[]).map((s) => (
              <option key={s} value={s}>
                {STATUS_LABEL[s]}
              </option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Lead">
          <SelectInput value={lead} onChange={(e) => setLead(e.target.value)}>
            <option value="">No lead</option>
            {memberIds.map((id) => (
              <option key={id} value={id}>
                {getUserDetails(id)?.display_name ?? id}
              </option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Start date">
          <TextInput type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field label="Target date">
          <TextInput type="date" value={target} onChange={(e) => setTarget(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
});
