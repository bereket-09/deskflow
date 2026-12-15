/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import type { TSupportDesk, TTicketChannel } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { Field, Modal, PRIORITY_OPTIONS, SelectInput, TextArea, TextInput, errorText } from "../ui";

type Props = {
  open: boolean;
  onClose: () => void;
  desk: TSupportDesk;
  onCreated: () => void;
  defaultCustomer?: string;
};

export function LogTicketModal({ open, onClose, desk, onCreated, defaultCustomer = "" }: Props) {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [customer, setCustomer] = useState(defaultCustomer);
  const [contact, setContact] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState(desk.default_priority || "medium");
  const [channel, setChannel] = useState<TTicketChannel>("phone");
  const [saving, setSaving] = useState(false);

  const { data: customers } = useSWR(open ? ["support-customers", slug] : null, () =>
    supportService.listCustomers(slug, { active: true })
  );
  const { data: contacts } = useSWR(open && customer ? ["support-contacts", slug, customer] : null, () =>
    supportService.listContacts(slug, { customer })
  );

  const reset = () => {
    setName("");
    setDescription("");
    setContact("");
    setPriority(desk.default_priority || "medium");
  };

  const submit = async () => {
    if (!name.trim()) return;
    setSaving(true);
    try {
      const ticket = await supportService.createTicket(slug, {
        desk: desk.id,
        name: name.trim(),
        description_html: description
          .split(/\n{2,}/)
          .map((p) => `<p>${p.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/\n/g, "<br>")}</p>`)
          .join(""),
        customer: customer || undefined,
        contact: contact || undefined,
        priority,
        channel,
      });
      setToast({ type: "success", title: "Ticket logged", message: `${ticket.key} created` });
      reset();
      onCreated();
    } catch (err) {
      setToast({ type: "error", title: "Could not log ticket", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`Log a ticket in ${desk.display_name || desk.project_name}`}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Create ticket"
            loading={saving}
            disabled={!name.trim()}
            onClick={submit}
          />
        </>
      }
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Customer">
          <SelectInput
            value={customer}
            onChange={(e) => {
              setCustomer(e.target.value);
              setContact("");
            }}
          >
            <option value="">— No customer —</option>
            {customers?.results.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Contact (reporter)">
          <SelectInput value={contact} onChange={(e) => setContact(e.target.value)} disabled={!customer}>
            <option value="">— None —</option>
            {contacts?.results.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name ? `${c.name} · ${c.email}` : c.email}
              </option>
            ))}
          </SelectInput>
        </Field>
      </div>
      <Field label="Title">
        <TextInput
          // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="What is the customer reporting?"
          maxLength={255}
        />
      </Field>
      <Field label="Details" hint="What they said, affected numbers or sites, timestamps (UTC), error codes.">
        <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={5} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Priority">
          <SelectInput value={priority} onChange={(e) => setPriority(e.target.value)}>
            {PRIORITY_OPTIONS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Received via">
          <SelectInput value={channel} onChange={(e) => setChannel(e.target.value as TTicketChannel)}>
            <option value="phone">Phone call</option>
            <option value="chat">Chat</option>
            <option value="email">Email (forwarded)</option>
            <option value="agent">Raised by the team</option>
          </SelectInput>
        </Field>
      </div>
    </Modal>
  );
}
