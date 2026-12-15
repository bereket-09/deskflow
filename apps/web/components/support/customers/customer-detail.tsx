/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import type { TCustomer, TCustomerContact } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { LogTicketModal } from "../queue/log-ticket-modal";
import {
  Card,
  Checkbox,
  EmptyState,
  Field,
  Modal,
  PriorityBadge,
  TextInput,
  TierBadge,
  errorText,
  timeAgo,
} from "../ui";
import { CustomerBoards } from "./customer-boards";
import { CustomerFormModal } from "./customer-form";

export function CustomerDetail() {
  const { workspaceSlug, customerId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const id = customerId?.toString() ?? "";
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [addingContact, setAddingContact] = useState(false);
  const [inviteLink, setInviteLink] = useState<{ email: string; link: string } | null>(null);
  const [ticketFilter, setTicketFilter] = useState<"open" | "closed" | undefined>("open");
  const [logOpen, setLogOpen] = useState(false);

  const {
    data: customer,
    mutate,
    error,
  } = useSWR(slug && id ? ["support-customer", slug, id] : null, () => supportService.getCustomer(slug, id));
  const { data: tickets, mutate: mutateTickets } = useSWR(
    slug && id ? ["support-customer-tickets", slug, id, ticketFilter] : null,
    () => supportService.customerTickets(slug, id, ticketFilter)
  );
  const { data: desks } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));

  if (error) return <div className="p-6 text-13 text-tertiary">Customer not found.</div>;
  if (!customer) return <div className="p-6 text-13 text-tertiary">Loading…</div>;

  const save = async (payload: Partial<TCustomer>) => {
    setSaving(true);
    try {
      await supportService.updateCustomer(slug, id, payload);
      setEditing(false);
      void mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  const toggleActive = async () => {
    await save({ is_active: !customer.is_active });
    setToast({
      type: "success",
      title: customer.is_active ? "Customer deactivated" : "Customer reactivated",
      message: customer.is_active ? "Their contacts now only see their own tickets." : customer.name,
    });
  };

  const invite = async (contact: TCustomerContact) => {
    try {
      const res = await supportService.inviteContact(slug, contact.id);
      setInviteLink({ email: contact.email, link: res.invite_link });
      void mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not create invite", message: errorText(err) });
    }
  };

  const toggleContact = async (contact: TCustomerContact, patch: Partial<TCustomerContact>) => {
    try {
      await supportService.updateContact(slug, contact.id, patch);
      void mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not update contact", message: errorText(err) });
    }
  };

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 p-6">
      <div className="flex items-start gap-3">
        <div className="flex-1">
          <Link href={`/${slug}/support/customers/`} className="text-12 text-tertiary hover:underline">
            ← Customers
          </Link>
          <div className="mt-1 flex items-center gap-2">
            <h1 className="text-20 font-semibold text-primary">{customer.name}</h1>
            <TierBadge tier={customer.sla_tier} />
            {!customer.is_active && (
              <span className="rounded bg-layer-2 px-1.5 py-0.5 text-11 text-tertiary">Inactive</span>
            )}
          </div>
          <p className="mt-1 text-13 text-tertiary">
            {customer.email_domains.length ? customer.email_domains.join(", ") : "No email domains"}
            {customer.contract_reference && ` · Contract ${customer.contract_reference}`}
          </p>
        </div>
        <Button variant="secondary" size="md" stretch="auto" label="Edit" onClick={() => setEditing(true)} />
        <Button
          variant={customer.is_active ? "danger-outline" : "secondary"}
          size="md"
          stretch="auto"
          label={customer.is_active ? "Deactivate" : "Reactivate"}
          onClick={toggleActive}
        />
      </div>

      <div className="grid grid-cols-3 gap-3">
        <Stat label="Open tickets" value={customer.stats.open} />
        <Stat label="Open P1" value={customer.stats.p1_open} danger={customer.stats.p1_open > 0} />
        <Stat label="All-time tickets" value={customer.stats.total} />
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_380px]">
        <Card
          title="Tickets"
          actions={
            <>
              {(["open", "closed", undefined] as const).map((f) => (
                <button
                  key={f ?? "all"}
                  type="button"
                  onClick={() => setTicketFilter(f)}
                  className={cn(
                    "rounded px-2 py-0.5 text-12",
                    ticketFilter === f ? "bg-layer-2 font-medium text-primary" : "text-tertiary hover:text-primary"
                  )}
                >
                  {f === "open" ? "Open" : f === "closed" ? "Closed" : "All"}
                </button>
              ))}
              {desks?.[0] && (
                <Button
                  variant="primary"
                  size="sm"
                  stretch="auto"
                  label="Log ticket"
                  onClick={() => setLogOpen(true)}
                />
              )}
            </>
          }
        >
          {tickets?.results.length ? (
            <ul className="-my-2 divide-y divide-[var(--border-color-subtle,transparent)]">
              {tickets.results.map((t) => (
                <li key={t.id} className="flex items-center gap-3 py-2">
                  <PriorityBadge label={t.priority_label} />
                  <span className="font-mono w-20 text-12 text-tertiary">{t.key}</span>
                  <Link
                    href={`/${slug}/browse/${t.key}/`}
                    className="flex-1 truncate text-13 text-primary hover:underline"
                  >
                    {t.name}
                  </Link>
                  <span className="text-12 text-secondary">{t.state_name}</span>
                  <span className="w-16 text-right text-12 text-tertiary">{timeAgo(t.created_at)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-13 text-tertiary">No tickets.</p>
          )}
        </Card>

        <div className="flex flex-col gap-5">
          <Card
            title={`Contacts (${customer.contacts.length})`}
            actions={
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label="Add contact"
                onClick={() => setAddingContact(true)}
              />
            }
          >
            {customer.contacts.length === 0 ? (
              <EmptyState
                title="No contacts"
                body="Add the people who raise tickets, then invite them to the portal."
              />
            ) : (
              <ul className="-my-2 flex flex-col divide-y divide-[var(--border-color-subtle,transparent)]">
                {customer.contacts.map((c) => (
                  <li key={c.id} className="flex flex-col gap-1.5 py-2.5">
                    <div className="flex items-center gap-2">
                      <div className="min-w-0 flex-1">
                        <p
                          className={cn(
                            "truncate text-13 font-medium",
                            c.is_active ? "text-primary" : "text-tertiary line-through"
                          )}
                        >
                          {c.name || c.email}
                        </p>
                        <p className="truncate text-12 text-tertiary">
                          {c.email}
                          {c.phone && ` · ${c.phone}`}
                        </p>
                      </div>
                      <PortalStatus contact={c} />
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-12">
                      {c.is_active && (
                        <button type="button" className="text-accent-primary hover:underline" onClick={() => invite(c)}>
                          {c.has_portal_access
                            ? "Send sign-in link"
                            : c.pending_invite
                              ? "Resend invite"
                              : "Invite to portal"}
                        </button>
                      )}
                      <button
                        type="button"
                        className="text-tertiary hover:text-primary"
                        onClick={() =>
                          toggleContact(c, { can_view_organisation_tickets: !c.can_view_organisation_tickets })
                        }
                      >
                        {c.can_view_organisation_tickets ? "Sees all org tickets" : "Sees own tickets only"}
                      </button>
                      <button
                        type="button"
                        className="text-tertiary hover:text-danger-primary"
                        onClick={() => toggleContact(c, { is_active: !c.is_active })}
                      >
                        {c.is_active ? "Remove access" : "Restore access"}
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <CustomerBoards slug={slug} customerId={id} />

          {customer.incidents.length > 0 && (
            <Card title={`Incidents (${customer.incidents.length})`}>
              <ul className="-my-2 divide-y divide-[var(--border-color-subtle,transparent)]">
                {customer.incidents.map((i) => (
                  <li key={i.id} className="flex items-center gap-2 py-2">
                    <span className="min-w-0 flex-1 truncate text-13 text-primary">{i.title}</span>
                    <span className="text-12 text-tertiary">
                      {i.ticket_count} {i.ticket_count === 1 ? "ticket" : "tickets"}
                    </span>
                    <span className="w-16 text-right text-12 text-tertiary">
                      {i.is_resolved ? "Resolved" : "Ongoing"}
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {customer.notes && (
            <Card title="Internal notes">
              <p className="text-13 whitespace-pre-wrap text-secondary">{customer.notes}</p>
            </Card>
          )}
        </div>
      </div>

      <CustomerFormModal
        open={editing}
        initial={customer}
        title="Edit customer"
        saving={saving}
        onClose={() => setEditing(false)}
        onSubmit={save}
      />
      <AddContactModal
        open={addingContact}
        customerId={id}
        onClose={() => setAddingContact(false)}
        onCreated={(link) => {
          setAddingContact(false);
          void mutate();
          if (link) setInviteLink(link);
        }}
      />
      <Modal
        open={!!inviteLink}
        title="Invite sent"
        onClose={() => setInviteLink(null)}
        footer={<Button variant="primary" size="md" stretch="auto" label="Done" onClick={() => setInviteLink(null)} />}
      >
        <p className="text-13 text-secondary">
          We emailed an invite to <strong className="text-primary">{inviteLink?.email}</strong>. You can also send this
          link yourself (Slack, WhatsApp, Teams). It works once and expires in 14 days.
        </p>
        <div className="flex gap-2">
          <TextInput readOnly value={inviteLink?.link ?? ""} onFocus={(e) => e.target.select()} />
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            label="Copy"
            onClick={() => {
              void navigator.clipboard.writeText(inviteLink?.link ?? "");
              setToast({ type: "success", title: "Copied", message: "Invite link copied" });
            }}
          />
        </div>
      </Modal>
      {desks?.[0] && (
        <LogTicketModal
          open={logOpen}
          desk={desks[0]}
          defaultCustomer={id}
          onClose={() => setLogOpen(false)}
          onCreated={() => {
            setLogOpen(false);
            void mutate();
            void mutateTickets();
          }}
        />
      )}
    </div>
  );
}

function Stat({ label, value, danger }: { label: string; value: number; danger?: boolean }) {
  return (
    <div className="rounded-lg border border-subtle bg-surface-1 px-4 py-3">
      <p className="text-12 text-tertiary">{label}</p>
      <p className={cn("text-20 font-semibold", danger ? "text-danger-primary" : "text-primary")}>{value}</p>
    </div>
  );
}

function PortalStatus({ contact }: { contact: TCustomerContact }) {
  if (!contact.is_active) return <span className="text-11 text-tertiary">No access</span>;
  if (contact.has_portal_access)
    return (
      <span
        className="rounded bg-success-subtle px-1.5 py-0.5 text-11 text-success-primary"
        title="Signed in to the portal"
      >
        Portal · {contact.last_seen_at ? timeAgo(contact.last_seen_at) : "active"}
      </span>
    );
  if (contact.pending_invite)
    return <span className="rounded bg-accent-subtle px-1.5 py-0.5 text-11 text-accent-primary">Invited</span>;
  return <span className="text-11 text-tertiary">Not invited</span>;
}

function AddContactModal({
  open,
  customerId,
  onClose,
  onCreated,
}: {
  open: boolean;
  customerId: string;
  onClose: () => void;
  onCreated: (invite: { email: string; link: string } | null) => void;
}) {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [orgView, setOrgView] = useState(true);
  const [sendInvite, setSendInvite] = useState(true);
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    setSaving(true);
    try {
      const contact = await supportService.createContact(slug, {
        customer: customerId,
        name: name.trim(),
        email: email.trim(),
        phone: phone.trim(),
        can_view_organisation_tickets: orgView,
      });
      let invite = null;
      if (sendInvite) {
        const res = await supportService.inviteContact(slug, contact.id);
        invite = { email: contact.email, link: res.invite_link };
      }
      setName("");
      setEmail("");
      setPhone("");
      onCreated(invite);
    } catch (err) {
      setToast({ type: "error", title: "Could not add contact", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add contact"
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label={sendInvite ? "Add and invite" : "Add contact"}
            loading={saving}
            disabled={!email.includes("@")}
            onClick={submit}
          />
        </>
      }
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Name">
          {/* oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor) */}
          <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Phone">
          <TextInput value={phone} onChange={(e) => setPhone(e.target.value)} />
        </Field>
      </div>
      <Field label="Email">
        <TextInput
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="name@company.com"
        />
      </Field>
      <Checkbox
        checked={orgView}
        onChange={setOrgView}
        label="Can see every ticket from their organisation"
        hint="Turn off for people who should only see tickets they raised."
      />
      <Checkbox
        checked={sendInvite}
        onChange={setSendInvite}
        label="Invite to the client portal now"
        hint="They get an email with a sign-in link. No password to set up."
      />
    </Modal>
  );
}
