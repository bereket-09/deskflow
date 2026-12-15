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
import type { TSLACalendar, TSLAPolicy, TSLATargetRow } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { Card, Checkbox, EmptyState, Field, Modal, SelectInput, TextInput, errorText } from "../ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const PRIORITIES = [
  { key: "urgent", label: "P1" },
  { key: "high", label: "P2" },
  { key: "medium", label: "P3" },
  { key: "low", label: "P4" },
];
const TIERS = [
  { key: "", label: "All tiers" },
  { key: "standard", label: "Standard" },
  { key: "premium", label: "Premium" },
  { key: "enterprise", label: "Enterprise" },
];

const minutesText = (m: number) =>
  m % 60 === 0 ? `${m / 60}h` : m > 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`;

/** "30m", "2h", "1h 30m" or plain minutes. */
function parseDuration(text: string): number {
  const t = text.trim().toLowerCase();
  let total = 0;
  const hours = /(\d+(?:\.\d+)?)\s*h/.exec(t);
  const mins = /(\d+)\s*m/.exec(t);
  if (hours) total += Math.round(parseFloat(hours[1]) * 60);
  if (mins) total += parseInt(mins[1], 10);
  if (!hours && !mins && /^\d+$/.test(t)) total = parseInt(t, 10);
  return total;
}

type TargetDraft = { priority: string; tier: string; fr: string; res: string };

export function SlaSettings() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data: calendars, mutate: mutateCal } = useSWR(slug ? ["sla-calendars", slug] : null, () =>
    supportService.listCalendars(slug)
  );
  const { data: policies, mutate: mutatePol } = useSWR(slug ? ["sla-policies", slug] : null, () =>
    supportService.listPolicies(slug)
  );
  const { data: desks } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));
  const [calEdit, setCalEdit] = useState<Partial<TSLACalendar> | null>(null);
  const [polEdit, setPolEdit] = useState<{ policy: Partial<TSLAPolicy>; targets: TargetDraft[] } | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (fn: () => Promise<unknown>, done?: () => void) => {
    setBusy(true);
    try {
      await fn();
      done?.();
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const empty = (calendars?.length ?? 0) === 0 && (policies?.length ?? 0) === 0;

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-6 p-6">
      <div>
        <h1 className="text-18 font-semibold text-primary">SLA policies</h1>
        <p className="mt-1 text-13 text-tertiary">
          Targets by priority and customer tier. The clock runs inside the calendar and stops while a ticket waits on
          the customer.
        </p>
      </div>

      {empty && (
        <EmptyState
          title="No SLA set up yet"
          body="Create a standard policy with business hours and a 24/7 calendar, then adjust it."
          action={
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label="Create default policy"
              loading={busy}
              onClick={() =>
                void run(
                  () => supportService.createSlaDefaults(slug),
                  () => {
                    void mutateCal();
                    void mutatePol();
                  }
                )
              }
            />
          }
        />
      )}

      <Card
        title="Policies"
        actions={
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="New policy"
            disabled={!calendars?.length}
            onClick={() =>
              setPolEdit({
                policy: {
                  name: "",
                  calendar: calendars?.[0]?.id,
                  desk: null,
                  is_active: true,
                  warn_at_percent: 80,
                  pause_state_ids: [],
                },
                targets: PRIORITIES.map((p) => ({ priority: p.key, tier: "", fr: "1h", res: "8h" })),
              })
            }
          />
        }
      >
        <ul className="flex flex-col divide-y divide-subtle">
          {policies?.map((p) => (
            <li key={p.id} className="flex items-center gap-3 py-2.5 text-13">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-primary">
                  {p.name} {!p.is_active && <span className="text-tertiary">(off)</span>}
                </p>
                <p className="text-12 text-tertiary">
                  {p.desk ? (desks?.find((d) => d.id === p.desk)?.display_name ?? "One desk") : "All desks"} ·{" "}
                  {calendars?.find((c) => c.id === p.calendar)?.name} · {p.targets.length} targets
                </p>
              </div>
              <button
                type="button"
                className="text-12 text-accent-primary hover:underline"
                onClick={() =>
                  setPolEdit({
                    policy: p,
                    targets: p.targets.map((t) => ({
                      priority: t.priority,
                      tier: t.tier,
                      fr: minutesText(t.first_response_minutes),
                      res: minutesText(t.resolution_minutes),
                    })),
                  })
                }
              >
                Edit
              </button>
              <button
                type="button"
                className="text-12 text-tertiary hover:underline"
                onClick={() =>
                  void run(
                    () => supportService.deletePolicy(slug, p.id),
                    () => void mutatePol()
                  )
                }
              >
                Delete
              </button>
            </li>
          ))}
          {policies?.length === 0 && <li className="py-2 text-13 text-tertiary">No policies.</li>}
        </ul>
      </Card>

      <Card
        title="Calendars"
        actions={
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="New calendar"
            onClick={() =>
              setCalEdit({
                name: "",
                time_zone: "UTC",
                is_24x7: false,
                business_days: [0, 1, 2, 3, 4],
                start_time: "09:00",
                end_time: "17:00",
                holidays: [],
              })
            }
          />
        }
      >
        <ul className="flex flex-col divide-y divide-subtle">
          {calendars?.map((c) => (
            <li key={c.id} className="flex items-center gap-3 py-2.5 text-13">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-primary">{c.name}</p>
                <p className="text-12 text-tertiary">
                  {c.is_24x7
                    ? "24/7"
                    : `${c.business_days.map((d) => DAYS[d]).join(", ")} ${c.start_time}–${c.end_time} ${c.time_zone}`}
                  {c.holidays.length > 0 && ` · ${c.holidays.length} holidays`}
                </p>
              </div>
              <button
                type="button"
                className="text-12 text-accent-primary hover:underline"
                onClick={() => setCalEdit(c)}
              >
                Edit
              </button>
              <button
                type="button"
                className="text-12 text-tertiary hover:underline"
                onClick={() =>
                  void run(
                    () => supportService.deleteCalendar(slug, c.id),
                    () => void mutateCal()
                  )
                }
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      </Card>

      {/* calendar editor */}
      <Modal
        open={!!calEdit}
        wide
        title={calEdit?.id ? "Edit calendar" : "New calendar"}
        onClose={() => setCalEdit(null)}
        footer={
          <>
            <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={() => setCalEdit(null)} />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label="Save"
              loading={busy}
              disabled={!calEdit?.name?.trim()}
              onClick={() =>
                calEdit &&
                void run(
                  () => supportService.saveCalendar(slug, calEdit, calEdit.id),
                  () => {
                    setCalEdit(null);
                    void mutateCal();
                  }
                )
              }
            />
          </>
        }
      >
        {calEdit && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Name">
                <TextInput
                  value={calEdit.name ?? ""}
                  onChange={(e) => setCalEdit({ ...calEdit, name: e.target.value })}
                />
              </Field>
              <Field label="Time zone" hint="IANA name, e.g. Europe/Berlin or Africa/Addis_Ababa">
                <TextInput
                  value={calEdit.time_zone ?? "UTC"}
                  onChange={(e) => setCalEdit({ ...calEdit, time_zone: e.target.value })}
                />
              </Field>
            </div>
            <Checkbox
              checked={!!calEdit.is_24x7}
              onChange={(v) => setCalEdit({ ...calEdit, is_24x7: v })}
              label="Round the clock (24/7)"
            />
            {!calEdit.is_24x7 && (
              <>
                <div className="flex flex-wrap gap-3">
                  {DAYS.map((d, i) => (
                    <Checkbox
                      key={d}
                      label={d}
                      checked={!!calEdit.business_days?.includes(i)}
                      onChange={(v) =>
                        setCalEdit({
                          ...calEdit,
                          business_days: v
                            ? [...(calEdit.business_days ?? []), i]
                            : (calEdit.business_days ?? []).filter((x) => x !== i),
                        })
                      }
                    />
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Opens">
                    <TextInput
                      type="time"
                      value={calEdit.start_time ?? "09:00"}
                      onChange={(e) => setCalEdit({ ...calEdit, start_time: e.target.value })}
                    />
                  </Field>
                  <Field label="Closes">
                    <TextInput
                      type="time"
                      value={calEdit.end_time ?? "17:00"}
                      onChange={(e) => setCalEdit({ ...calEdit, end_time: e.target.value })}
                    />
                  </Field>
                </div>
              </>
            )}
            <Field label="Holidays" hint="One per line: 2026-12-25 Christmas">
              <textarea
                className="min-h-20 w-full rounded-md border border-subtle bg-surface-1 px-2.5 py-2 text-13 text-primary"
                value={(calEdit.holidays ?? []).map((h) => `${h.date} ${h.name}`.trim()).join("\n")}
                onChange={(e) =>
                  setCalEdit({
                    ...calEdit,
                    holidays: e.target.value
                      .split("\n")
                      .map((line) => line.trim())
                      .filter(Boolean)
                      .map((line) => ({ date: line.slice(0, 10), name: line.slice(10).trim() })),
                  })
                }
              />
            </Field>
          </>
        )}
      </Modal>

      {/* policy editor */}
      <Modal
        open={!!polEdit}
        wide
        title={polEdit?.policy.id ? "Edit policy" : "New policy"}
        onClose={() => setPolEdit(null)}
        footer={
          <>
            <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={() => setPolEdit(null)} />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label="Save"
              loading={busy}
              disabled={!polEdit?.policy.name?.trim()}
              onClick={() => {
                if (!polEdit) return;
                const targets: TSLATargetRow[] = polEdit.targets.map((t) => ({
                  priority: t.priority,
                  tier: t.tier,
                  first_response_minutes: parseDuration(t.fr),
                  resolution_minutes: parseDuration(t.res),
                }));
                void run(
                  () => supportService.savePolicy(slug, { ...polEdit.policy, targets }, polEdit.policy.id),
                  () => {
                    setPolEdit(null);
                    void mutatePol();
                  }
                );
              }}
            />
          </>
        }
      >
        {polEdit && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Name">
                <TextInput
                  value={polEdit.policy.name ?? ""}
                  onChange={(e) => setPolEdit({ ...polEdit, policy: { ...polEdit.policy, name: e.target.value } })}
                />
              </Field>
              <Field label="Calendar">
                <SelectInput
                  value={polEdit.policy.calendar ?? ""}
                  onChange={(e) => setPolEdit({ ...polEdit, policy: { ...polEdit.policy, calendar: e.target.value } })}
                >
                  {calendars?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </SelectInput>
              </Field>
              <Field label="Applies to">
                <SelectInput
                  value={polEdit.policy.desk ?? ""}
                  onChange={(e) =>
                    setPolEdit({ ...polEdit, policy: { ...polEdit.policy, desk: e.target.value || null } })
                  }
                >
                  <option value="">All desks</option>
                  {desks?.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.display_name || d.project_name}
                    </option>
                  ))}
                </SelectInput>
              </Field>
              <Field label="Warn when this share of the time is used" hint="Percent, 1 to 100">
                <TextInput
                  type="number"
                  min={1}
                  max={100}
                  value={polEdit.policy.warn_at_percent ?? 80}
                  onChange={(e) =>
                    setPolEdit({ ...polEdit, policy: { ...polEdit.policy, warn_at_percent: Number(e.target.value) } })
                  }
                />
              </Field>
            </div>
            <Checkbox
              checked={polEdit.policy.is_active ?? true}
              onChange={(v) => setPolEdit({ ...polEdit, policy: { ...polEdit.policy, is_active: v } })}
              label="Active"
              hint="The desk's “Waiting on customer” state always pauses the clock."
            />
            <div>
              <p className="mb-1.5 text-12 font-medium text-secondary">Targets (use 30m, 2h, 1h 30m)</p>
              <table className="w-full text-13">
                <thead>
                  <tr className="text-left text-12 text-tertiary">
                    <th className="w-16 font-medium">Priority</th>
                    <th className="font-medium">Tier</th>
                    <th className="font-medium">First response</th>
                    <th className="font-medium">Resolution</th>
                    <th className="w-8" />
                  </tr>
                </thead>
                <tbody>
                  {polEdit.targets.map((t, i) => {
                    const set = (patch: Partial<TargetDraft>) =>
                      setPolEdit({
                        ...polEdit,
                        targets: polEdit.targets.map((x, j) => (j === i ? { ...x, ...patch } : x)),
                      });
                    return (
                      // oxlint-disable-next-line react/no-array-index-key -- tiers are edited positionally and have no stable id
                      <tr key={i}>
                        <td className="py-1 pr-2">
                          <SelectInput value={t.priority} onChange={(e) => set({ priority: e.target.value })}>
                            {PRIORITIES.map((p) => (
                              <option key={p.key} value={p.key}>
                                {p.label}
                              </option>
                            ))}
                          </SelectInput>
                        </td>
                        <td className="py-1 pr-2">
                          <SelectInput value={t.tier} onChange={(e) => set({ tier: e.target.value })}>
                            {TIERS.map((x) => (
                              <option key={x.key} value={x.key}>
                                {x.label}
                              </option>
                            ))}
                          </SelectInput>
                        </td>
                        <td className="py-1 pr-2">
                          <TextInput value={t.fr} onChange={(e) => set({ fr: e.target.value })} />
                        </td>
                        <td className="py-1 pr-2">
                          <TextInput value={t.res} onChange={(e) => set({ res: e.target.value })} />
                        </td>
                        <td>
                          <button
                            type="button"
                            aria-label="Remove target"
                            className="text-tertiary hover:text-primary"
                            onClick={() =>
                              setPolEdit({ ...polEdit, targets: polEdit.targets.filter((_, j) => j !== i) })
                            }
                          >
                            ×
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <button
                type="button"
                className="mt-1.5 text-12 text-accent-primary hover:underline"
                onClick={() =>
                  setPolEdit({
                    ...polEdit,
                    targets: [...polEdit.targets, { priority: "medium", tier: "premium", fr: "30m", res: "4h" }],
                  })
                }
              >
                Add target
              </button>
            </div>
          </>
        )}
      </Modal>
    </div>
  );
}
