/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import { supportService } from "@/services/support.service";
import { EscalationControl } from "./escalation";
import { MergeTicketModal } from "./merge-ticket";
import { ChannelTag, SelectInput, TierBadge, errorText, timeAgo } from "./ui";

type Props = { workspaceSlug: string; issueId: string };

/** Customer and reporter of a support ticket, shown above the comments of a work item in a desk project. */
export function SupportTicketPanel({ workspaceSlug, issueId }: Props) {
  const [editing, setEditing] = useState(false);
  const [merging, setMerging] = useState(false);
  const [confirmUndo, setConfirmUndo] = useState(false);
  const [undoBusy, setUndoBusy] = useState(false);
  const { data, mutate } = useSWR(["support-issue-ticket", workspaceSlug, issueId], () =>
    supportService.issueTicket(workspaceSlug, issueId)
  );
  const { data: customers } = useSWR(editing ? ["support-customers", workspaceSlug] : null, () =>
    supportService.listCustomers(workspaceSlug, { active: true })
  );
  const ticket = data?.ticket;
  const [customer, setCustomer] = useState<string>("");
  const { data: contacts } = useSWR(editing && customer ? ["support-contacts", workspaceSlug, customer] : null, () =>
    supportService.listContacts(workspaceSlug, { customer })
  );

  const link = async (patch: { customer?: string | null; contact?: string | null }) => {
    try {
      await supportService.linkIssue(workspaceSlug, issueId, patch);
      void mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not update", message: errorText(err) });
    }
  };

  const undoMerge = async () => {
    setUndoBusy(true);
    try {
      await supportService.unmergeTicket(workspaceSlug, ticket!.id);
      void mutate();
      // comments, files and history moved back: reload so the page shows the new state
      window.setTimeout(() => window.location.reload(), 600);
    } catch (err) {
      setToast({ type: "error", title: "Could not undo the merge", message: errorText(err) });
      setUndoBusy(false);
      setConfirmUndo(false);
    }
  };

  if (!data) return null;

  return (
    <div className="mb-4 rounded-lg border border-subtle bg-layer-1 px-4 py-3">
      {/* fork: wraps in a narrow column (small windows) instead of overlapping */}
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <div className="min-w-[9rem] flex-1">
          <p className="text-11 font-semibold tracking-wide text-tertiary uppercase">Customer</p>
          {ticket?.customer ? (
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1">
              <Link
                href={`/${workspaceSlug}/support/customers/${ticket.customer}/`}
                className="min-w-0 text-14 font-medium [overflow-wrap:anywhere] text-primary hover:underline"
              >
                {ticket.customer_name}
              </Link>
              <TierBadge tier={ticket.customer_sla_tier} />
            </div>
          ) : (
            <p className="mt-0.5 text-13 text-tertiary">Not linked to a customer</p>
          )}
          {ticket?.reporter_email && (
            <p className="mt-0.5 text-12 [overflow-wrap:anywhere] text-secondary">
              Reported by {ticket.reporter_name || ticket.reporter_email}
              {ticket.reporter_name && <span className="text-tertiary"> · {ticket.reporter_email}</span>}
            </p>
          )}
        </div>
        {ticket && (
          <div className="flex flex-wrap gap-x-5 gap-y-1 text-12">
            <div>
              <p className="text-tertiary">Via</p>
              <ChannelTag channel={ticket.channel} />
            </div>
            <div>
              <p className="text-tertiary">First reply</p>
              <p className={ticket.first_response_at ? "text-secondary" : "font-medium text-danger-primary"}>
                {ticket.first_response_at ? timeAgo(ticket.first_response_at) : "Not yet"}
              </p>
            </div>
            <div>
              <p className="text-tertiary">Client last active</p>
              <p className="text-secondary">{timeAgo(ticket.last_customer_activity_at)}</p>
            </div>
          </div>
        )}
        {ticket && !ticket.merged_into && (
          <button
            type="button"
            className="shrink-0 text-12 text-accent-primary hover:underline"
            onClick={() => setMerging(true)}
          >
            Merge into…
          </button>
        )}
        <button
          type="button"
          className="shrink-0 text-12 text-accent-primary hover:underline"
          onClick={() => {
            setCustomer(ticket?.customer ?? "");
            setEditing(!editing);
          }}
        >
          {editing ? "Done" : ticket?.customer ? "Change" : "Link customer"}
        </button>
      </div>
      {ticket?.merged_into && (
        <p className="mt-2 text-12 text-secondary">
          Duplicate: merged into{" "}
          <Link
            href={`/${workspaceSlug}/browse/${ticket.merged_into_key}/`}
            className="text-accent-primary hover:underline"
          >
            {ticket.merged_into_key}
          </Link>
          . Comments and files now live there.{" "}
          {confirmUndo ? (
            <span>
              Reopen this ticket and move its comments, files and watchers back?{" "}
              <button
                type="button"
                disabled={undoBusy}
                className="text-accent-primary hover:underline"
                onClick={() => void undoMerge()}
              >
                {undoBusy ? "Undoing…" : "Undo merge"}
              </button>{" "}
              <button type="button" className="text-tertiary hover:underline" onClick={() => setConfirmUndo(false)}>
                Cancel
              </button>
            </span>
          ) : (
            <button type="button" className="text-accent-primary hover:underline" onClick={() => setConfirmUndo(true)}>
              Undo merge
            </button>
          )}
        </p>
      )}
      {ticket && (
        <div className="mt-3 border-t border-subtle pt-3">
          <EscalationControl
            workspaceSlug={workspaceSlug}
            ticketId={ticket.id}
            level={ticket.escalation_level}
            onChanged={() => void mutate()}
          />
        </div>
      )}
      {editing && (
        <div className="mt-3 grid grid-cols-2 gap-3 border-t border-subtle pt-3">
          <SelectInput
            aria-label="Customer"
            value={customer}
            onChange={(e) => {
              setCustomer(e.target.value);
              void link({ customer: e.target.value || null, contact: null });
            }}
          >
            <option value="">— No customer —</option>
            {customers?.results.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </SelectInput>
          <SelectInput
            aria-label="Reporter"
            value={ticket?.reporter ?? ""}
            disabled={!customer}
            onChange={(e) => void link({ contact: e.target.value || null })}
          >
            <option value="">— No reporter —</option>
            {contacts?.results.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name ? `${c.name} · ${c.email}` : c.email}
              </option>
            ))}
          </SelectInput>
        </div>
      )}
      {ticket && (
        <MergeTicketModal
          workspaceSlug={workspaceSlug}
          ticket={ticket}
          open={merging}
          onClose={() => setMerging(false)}
          onMerged={() => {
            void mutate();
            // comments and activity of this work item just moved: reload so the page shows the new state
            window.setTimeout(() => window.location.reload(), 800);
          }}
        />
      )}
      <p className="mt-2 text-11 text-tertiary">
        Comments are internal notes by default. Switch a comment to <strong>Public</strong> to reply to the customer: it
        shows in their portal and is emailed to the reporter.
      </p>
    </div>
  );
}
