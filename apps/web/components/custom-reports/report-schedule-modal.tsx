/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { Checkbox, Field, Modal, SelectInput, errorText, timeAgo } from "@/components/support/ui";
import { useMember } from "@/hooks/store/use-member";
import { customReportsService } from "@/services/custom-reports.service";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** Email a saved report to chosen members every day or week. */
export const ReportScheduleModal = observer(function ReportScheduleModal({
  slug,
  reportId,
  reportName,
  onClose,
}: {
  slug: string;
  reportId: string;
  reportName: string;
  onClose: () => void;
}) {
  const {
    getUserDetails,
    workspace: { workspaceMemberIds },
  } = useMember();
  const { data, mutate } = useSWR(["report-schedules", slug, reportId], () =>
    customReportsService.schedules(slug, reportId)
  );
  const [frequency, setFrequency] = useState<"daily" | "weekly">("weekly");
  const [weekday, setWeekday] = useState(0);
  const [hour, setHour] = useState(8);
  const [picked, setPicked] = useState<string[]>([]);
  const people = (workspaceMemberIds ?? [])
    .map((id) => getUserDetails(id))
    .filter((u): u is NonNullable<typeof u> => !!u && !u.email?.endsWith(".invalid"));
  const nameOf = (id: string) => getUserDetails(id)?.display_name ?? "Someone";
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    }
  };
  return (
    <Modal
      open
      wide
      title={`Schedule "${reportName}"`}
      onClose={onClose}
      footer={<Button variant="secondary" size="md" stretch="auto" label="Close" onClick={onClose} />}
    >
      {data?.map((s) => (
        <div key={s.id} className="flex items-center gap-3 border-b border-subtle pb-2 text-13">
          <div className="min-w-0 flex-1">
            <p className="text-primary">
              {s.frequency === "daily" ? "Every day" : `Every ${DAYS[s.weekday]}`} at{" "}
              {String(s.send_hour).padStart(2, "0")}:00
              {s.is_active ? "" : " (paused)"}
            </p>
            <p className="truncate text-12 text-tertiary">
              To {s.recipients.map(nameOf).join(", ")}
              {s.last_sent_at ? ` · last sent ${timeAgo(s.last_sent_at)}` : ""}
              {s.last_error ? ` · failed: ${s.last_error}` : ""}
            </p>
          </div>
          <button
            type="button"
            className="text-12 text-secondary hover:text-primary"
            onClick={() =>
              void run(async () => {
                const r = await customReportsService.sendScheduleNow(slug, s.id);
                setToast({
                  type: r.error ? "error" : "success",
                  title: r.error ? "Send failed" : `Sent to ${r.sent} people`,
                });
              })
            }
          >
            Send now
          </button>
          <button
            type="button"
            className="text-12 text-secondary hover:text-primary"
            onClick={() => void run(() => customReportsService.updateSchedule(slug, s.id, { is_active: !s.is_active }))}
          >
            {s.is_active ? "Pause" : "Resume"}
          </button>
          <button
            type="button"
            className="text-12 text-secondary hover:text-primary"
            onClick={() => void run(() => customReportsService.deleteSchedule(slug, s.id))}
          >
            Delete
          </button>
        </div>
      ))}
      <p className="text-12 font-medium text-secondary">New schedule</p>
      <div className="flex gap-2">
        <Field label="Repeat">
          <SelectInput value={frequency} onChange={(e) => setFrequency(e.target.value as "daily" | "weekly")}>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
          </SelectInput>
        </Field>
        {frequency === "weekly" && (
          <Field label="On">
            <SelectInput value={weekday} onChange={(e) => setWeekday(Number(e.target.value))}>
              {DAYS.map((d, i) => (
                <option key={d} value={i}>
                  {d}
                </option>
              ))}
            </SelectInput>
          </Field>
        )}
        <Field label="At (workspace time)">
          <SelectInput value={hour} onChange={(e) => setHour(Number(e.target.value))}>
            {Array.from({ length: 24 }, (_, h) => (
              <option key={h} value={h}>
                {String(h).padStart(2, "0")}:00
              </option>
            ))}
          </SelectInput>
        </Field>
      </div>
      <div className="max-h-40 overflow-y-auto">
        {people.map((u) => (
          <Checkbox
            key={u.id}
            checked={picked.includes(u.id)}
            label={u.display_name}
            onChange={(v) => setPicked(v ? [...picked, u.id] : picked.filter((p) => p !== u.id))}
          />
        ))}
      </div>
      <div>
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          label="Add schedule"
          disabled={picked.length === 0}
          onClick={() =>
            void run(async () => {
              await customReportsService.createSchedule(slug, reportId, {
                frequency,
                weekday,
                send_hour: hour,
                recipients: picked,
              });
              setPicked([]);
            })
          }
        />
      </div>
    </Modal>
  );
});
