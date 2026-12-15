/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import type { TEscalationLevel } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { Field, Modal, SelectInput, TextArea, errorText, timeAgo } from "./ui";

export const LEVEL_LABEL: Record<TEscalationLevel, string> = {
  l1: "L1",
  l2: "L2",
  l3: "L3",
  engineering: "Engineering",
};
const LEVELS: TEscalationLevel[] = ["l1", "l2", "l3", "engineering"];

export function LevelTag({ level }: { level: TEscalationLevel | undefined }) {
  if (!level || level === "l1") return null;
  return (
    <span className="rounded bg-layer-2 px-1.5 py-0.5 text-11 font-medium text-secondary">{LEVEL_LABEL[level]}</span>
  );
}

/** Escalation level, the Escalate action and the full history of a ticket. */
export function EscalationControl({
  workspaceSlug,
  ticketId,
  level,
  onChanged,
}: {
  workspaceSlug: string;
  ticketId: string;
  level: TEscalationLevel;
  onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [target, setTarget] = useState<TEscalationLevel>("l2");
  const [reason, setReason] = useState("");
  const [devProject, setDevProject] = useState("");
  const [busy, setBusy] = useState(false);
  const { data: history, mutate } = useSWR(["support-escalations", workspaceSlug, ticketId], () =>
    supportService.escalations(workspaceSlug, ticketId)
  );
  const { data: projects } = useSWR(open && target === "engineering" ? ["support-projects", workspaceSlug] : null, () =>
    supportService.listProjects(workspaceSlug)
  );

  const submit = async () => {
    setBusy(true);
    try {
      await supportService.escalate(workspaceSlug, ticketId, {
        level: target,
        reason,
        dev_project: target === "engineering" && devProject ? devProject : undefined,
      });
      setOpen(false);
      setReason("");
      void mutate();
      onChanged();
    } catch (err) {
      setToast({ type: "error", title: "Could not escalate", message: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const rows = history?.history ?? [];
  return (
    <div className="text-12">
      <div className="flex items-center gap-2">
        <span className="text-tertiary">Level</span>
        <span className="font-medium text-primary">{LEVEL_LABEL[level]}</span>
        <button
          type="button"
          className="text-accent-primary hover:underline"
          onClick={() => {
            setTarget(LEVELS[Math.min(LEVELS.indexOf(level) + 1, LEVELS.length - 1)]);
            setOpen(true);
          }}
        >
          Escalate
        </button>
        {rows.length > 0 && (
          <button type="button" className="text-tertiary hover:underline" onClick={() => setShowHistory(!showHistory)}>
            {showHistory ? "Hide history" : `History (${rows.length})`}
          </button>
        )}
      </div>
      {showHistory && (
        <ul className="mt-2 flex flex-col gap-1.5 border-l border-subtle pl-3">
          {rows.map((e) => (
            <li key={e.id} className="text-secondary">
              <span className="font-medium text-primary">
                {LEVEL_LABEL[e.from_level]} → {LEVEL_LABEL[e.to_level]}
              </span>{" "}
              by {e.escalated_by_name ?? "someone"} · {timeAgo(e.created_at)}
              {e.reason && <span className="block text-tertiary">{e.reason}</span>}
              {e.dev_issue_key && (
                <Link
                  href={`/${workspaceSlug}/browse/${e.dev_issue_key}/`}
                  className="text-accent-primary hover:underline"
                >
                  {e.dev_issue_key}
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
      <Modal
        open={open}
        title="Escalate ticket"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={() => setOpen(false)} />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label={busy ? "Escalating…" : "Escalate"}
              disabled={busy || (target !== "l1" && LEVELS.indexOf(target) > LEVELS.indexOf(level) && !reason.trim())}
              onClick={() => void submit()}
            />
          </>
        }
      >
        <Field label="Escalate to">
          <SelectInput value={target} onChange={(e) => setTarget(e.target.value as TEscalationLevel)}>
            {LEVELS.filter((l) => l !== level).map((l) => (
              <option key={l} value={l}>
                {LEVEL_LABEL[l]}
              </option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Reason" hint="Saved in the ticket history and as an internal note.">
          <TextArea value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        {target === "engineering" && (
          <Field label="Create a work item in" hint="Optional. The new item is linked to this ticket.">
            <SelectInput value={devProject} onChange={(e) => setDevProject(e.target.value)}>
              <option value="">— Do not create one —</option>
              {projects?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectInput>
          </Field>
        )}
      </Modal>
    </div>
  );
}
