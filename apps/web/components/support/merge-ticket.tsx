/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import type { TSupportTicket, TTicketHit } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { Modal, TextInput, errorText } from "./ui";

type Props = {
  workspaceSlug: string;
  ticket: TSupportTicket;
  open: boolean;
  onClose: () => void;
  onMerged: () => void;
};

/** Pick the ticket this one duplicates. Comments, files, watchers and contacts move there; this ticket is closed. */
export function MergeTicketModal({ workspaceSlug, ticket, open, onClose, onMerged }: Props) {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<TTicketHit | null>(null);
  const [busy, setBusy] = useState(false);
  const q = query.trim();
  const { data: hits } = useSWR(open ? ["support-ticket-search", workspaceSlug, ticket.id, q] : null, () =>
    supportService.searchTickets(workspaceSlug, q, ticket.id)
  );

  const close = () => {
    setQuery("");
    setPicked(null);
    onClose();
  };

  const merge = async () => {
    if (!picked) return;
    setBusy(true);
    try {
      const res = await supportService.mergeTicket(workspaceSlug, ticket.id, picked.id);
      const m = res.merge;
      setToast({
        type: "success",
        title: `${m.source} merged into ${m.target}`,
        message: `${m.comments} comments, ${m.attachments} files and ${m.watchers} watchers moved.`,
      });
      close();
      onMerged();
    } catch (err) {
      setToast({
        type: "error",
        title: "Could not merge",
        message: errorText((err as { response?: { data?: unknown } })?.response?.data ?? err),
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title={`Merge ${ticket.key} into…`}
      onClose={close}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={close} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label={picked ? `Merge into ${picked.key}` : "Merge"}
            disabled={!picked}
            loading={busy}
            onClick={merge}
          />
        </>
      }
    >
      <TextInput
        // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
        autoFocus
        placeholder="Search by key or title, e.g. SUP-12"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setPicked(null);
        }}
      />
      <ul className="-mx-2 max-h-64 overflow-y-auto">
        {hits?.map((h) => (
          <li key={h.id}>
            <button
              type="button"
              onClick={() => setPicked(h)}
              className={cn(
                "flex w-full items-center gap-3 rounded px-2 py-1.5 text-left hover:bg-layer-1",
                picked?.id === h.id && "bg-layer-1"
              )}
            >
              <span className="font-mono w-20 shrink-0 text-12 text-tertiary">{h.key}</span>
              <span className="min-w-0 flex-1 truncate text-13 text-primary">{h.name}</span>
              <span className="shrink-0 text-12 text-tertiary">{h.customer_name ?? "No customer"}</span>
            </button>
          </li>
        ))}
        {hits && hits.length === 0 && <li className="px-2 py-2 text-13 text-tertiary">No matching tickets.</li>}
      </ul>
      {picked && (
        <p className="text-12 text-secondary">
          {ticket.key} will be closed as a duplicate of {picked.key}. Its comments, attachments, watchers and customer
          contacts move to {picked.key}, and both tickets get a public note.
          {picked.customer && ticket.customer && picked.customer !== ticket.customer && (
            <span className="text-danger-primary"> These tickets belong to different customers.</span>
          )}
        </p>
      )}
    </Modal>
  );
}
