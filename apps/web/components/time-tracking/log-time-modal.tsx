/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { Checkbox, Field, Modal, TextArea, TextInput, errorText } from "@/components/support/ui";
import type { TTimeSummary, TWorkLog } from "@/services/time-tracking.service";
import { formatMinutes, isValidDuration, timeTrackingService } from "@/services/time-tracking.service";

type Props = {
  open: boolean;
  onClose: () => void;
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  summary?: TTimeSummary;
  /** Edit this entry instead of logging a new one */
  entry?: TWorkLog;
  onSaved: (summary: TTimeSummary) => void;
};

const pad = (n: number) => String(n).padStart(2, "0");

const toLocalInput = (date: Date) => {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
};

/** Jira's "Log time" dialog: time spent, when, remaining estimate, what was done, billable. */
export function LogTimeModal({ open, onClose, workspaceSlug, projectId, issueId, summary, entry, onSaved }: Props) {
  const [spent, setSpent] = useState("");
  const [started, setStarted] = useState(toLocalInput(new Date()));
  const [remainingMode, setRemainingMode] = useState<"auto" | "set">("auto");
  const [remaining, setRemaining] = useState("");
  const [description, setDescription] = useState("");
  const [billable, setBillable] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSpent(entry ? entry.duration : "");
    setStarted(toLocalInput(entry ? new Date(entry.started_at) : new Date()));
    setDescription(entry?.description ?? "");
    setBillable(entry?.billable ?? true);
    setRemainingMode("auto");
    setRemaining("");
  }, [open, entry]);

  const spentOk = isValidDuration(spent);
  const remainingOk = remainingMode === "auto" || remaining.trim() === "0" || isValidDuration(remaining);

  const submit = async () => {
    if (!spentOk || !remainingOk) return;
    setSaving(true);
    try {
      const payload = {
        time_spent: spent,
        started_at: new Date(started).toISOString(),
        description,
        billable,
        ...(remainingMode === "set" && !entry ? { remaining } : {}),
      };
      const result = entry
        ? await timeTrackingService.updateLog(workspaceSlug, projectId, issueId, entry.id, payload)
        : await timeTrackingService.logTime(workspaceSlug, projectId, issueId, payload);
      onSaved(result.summary);
      onClose();
    } catch (err) {
      setToast({
        type: "error",
        title: "Could not save time",
        message: errorText(err),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      title={entry ? "Edit work log" : "Log time"}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label={saving ? "Saving…" : entry ? "Save" : "Log time"}
            disabled={saving || !spentOk || !remainingOk}
            onClick={() => void submit()}
          />
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="grid grid-cols-2 gap-3">
          <Field label="Time spent" hint="e.g. 2h 30m, 45m, 1d (1d = 8h)">
            <TextInput
              // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
              autoFocus
              value={spent}
              onChange={(e) => setSpent(e.target.value)}
              placeholder="2h 30m"
              aria-invalid={spent !== "" && !spentOk}
              className={spent !== "" && !spentOk ? "border-danger-strong" : undefined}
            />
          </Field>
          <Field label="Date started">
            <TextInput type="datetime-local" value={started} onChange={(e) => setStarted(e.target.value)} />
          </Field>
        </div>

        {!entry && (
          <Field label="Remaining estimate">
            <div className="flex flex-col gap-1.5 text-13">
              <label className="flex items-center gap-2">
                <input type="radio" checked={remainingMode === "auto"} onChange={() => setRemainingMode("auto")} />
                Adjust automatically
                {summary?.remaining_minutes !== null && summary?.remaining_minutes !== undefined && (
                  <span className="text-tertiary">(now {formatMinutes(summary.remaining_minutes)})</span>
                )}
              </label>
              <label className="flex items-center gap-2">
                <input type="radio" checked={remainingMode === "set"} onChange={() => setRemainingMode("set")} />
                Set to
                <TextInput
                  value={remaining}
                  onChange={(e) => {
                    setRemaining(e.target.value);
                    setRemainingMode("set");
                  }}
                  placeholder="1d 4h"
                  className="!w-28"
                />
              </label>
            </div>
          </Field>
        )}

        <Field label="Work description">
          <TextArea
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What did you work on?"
          />
        </Field>
        <Checkbox
          checked={billable}
          onChange={setBillable}
          label="Billable"
          hint="Counts towards the customer's billable hours."
        />
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}
