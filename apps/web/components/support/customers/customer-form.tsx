/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { supportService } from "@/services/support.service";
import type { TCustomer, TSLATier } from "@/services/support.service";
import { Field, Modal, SelectInput, TextArea, TextInput } from "../ui";

type Props = {
  open: boolean;
  initial?: Partial<TCustomer>;
  title: string;
  saving: boolean;
  onClose: () => void;
  onSubmit: (data: Partial<TCustomer>) => void;
};

export function CustomerFormModal({ open, initial, title, saving, onClose, onSubmit }: Props) {
  const [name, setName] = useState("");
  const [domains, setDomains] = useState("");
  const [tier, setTier] = useState<TSLATier>("standard");
  const [contract, setContract] = useState("");
  const [notes, setNotes] = useState("");
  const [region, setRegion] = useState("");
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data: regions } = useSWR(open && slug ? ["support-regions", slug] : null, () =>
    supportService.listRegions(slug)
  );

  useEffect(() => {
    if (!open) return;
    setName(initial?.name ?? "");
    setDomains((initial?.email_domains ?? []).join(", "));
    setTier(initial?.sla_tier ?? "standard");
    setContract(initial?.contract_reference ?? "");
    setNotes(initial?.notes ?? "");
    setRegion(initial?.region ?? "");
  }, [open, initial]);

  const submit = () =>
    onSubmit({
      name: name.trim(),
      email_domains: domains
        .split(/[\s,]+/)
        .map((d) => d.trim())
        .filter(Boolean),
      sla_tier: tier,
      contract_reference: contract.trim(),
      region: region || null,
      notes,
    });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Save"
            loading={saving}
            disabled={!name.trim()}
            onClick={submit}
          />
        </>
      }
    >
      <Field label="Organisation name">
        {/* oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor) */}
        <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Acme Telecom" />
      </Field>
      <Field
        label="Email domains"
        hint="Emails from these domains are matched to this customer automatically. Separate with commas."
      >
        <TextInput value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="acme.com, acme.co.uk" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="SLA tier">
          <SelectInput value={tier} onChange={(e) => setTier(e.target.value as TSLATier)}>
            <option value="standard">Standard</option>
            <option value="premium">Premium</option>
            <option value="enterprise">Enterprise</option>
          </SelectInput>
        </Field>
        <Field label="Contract reference">
          <TextInput value={contract} onChange={(e) => setContract(e.target.value)} placeholder="MSA-2026-014" />
        </Field>
      </div>
      <Field label="Region" hint="Tickets from this customer are routed to whoever is on call in this region.">
        <SelectInput value={region} onChange={(e) => setRegion(e.target.value)}>
          <option value="">No region</option>
          {(regions ?? []).map((r) => (
            <option key={r.id} value={r.id}>
              {r.code} - {r.name}
            </option>
          ))}
        </SelectInput>
      </Field>
      <Field label="Internal notes" hint="Only your team sees this.">
        <TextArea value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} />
      </Field>
    </Modal>
  );
}
