/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { cn } from "@plane/utils";
import type { TSLAClock } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import { useSupportDesk } from "./use-support-desk";

export function formatMinutes(total: number | null | undefined): string {
  if (total === null || total === undefined) return "—";
  const m = Math.abs(Math.round(total));
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ${String(m % 60).padStart(2, "0")}m`;
  const d = Math.floor(h / 24);
  return `${d}d ${h % 24}h`;
}

const TONE = {
  neutral: "bg-layer-2 text-secondary",
  running: "bg-[#DEEBFF] text-[#0747A6] [[data-theme*=dark]_&]:bg-[#1C2B41] [[data-theme*=dark]_&]:text-[#85B8FF]",
  done: "bg-[#E3FCEF] text-[#006644] [[data-theme*=dark]_&]:bg-[#1C3329] [[data-theme*=dark]_&]:text-[#7EE2B8]",
  warn: "bg-[#FFF0B3] text-[#7F5F01] [[data-theme*=dark]_&]:bg-[#3D3000] [[data-theme*=dark]_&]:text-[#F5CD47]",
  breach:
    "bg-[#FFE2BD] text-[#974F0C] font-semibold [[data-theme*=dark]_&]:bg-[#4A2A00] [[data-theme*=dark]_&]:text-[#FCA700]",
} as const;

/** Text and colour for one SLA clock, shared by the work item chips and the queue column. */
export function clockView(clock: TSLAClock | undefined): { text: string; tone: keyof typeof TONE } | null {
  if (!clock || clock.status === "none") return null;
  const left = clock.remaining_minutes ?? 0;
  switch (clock.status) {
    case "met":
      return { text: `Met in ${formatMinutes(clock.used_minutes)}`, tone: "done" };
    case "breached":
      return { text: left < 0 ? `Overdue ${formatMinutes(left)}` : "Breached", tone: "breach" };
    case "paused":
      return { text: `Paused · ${formatMinutes(left)} left`, tone: "neutral" };
    default:
      return { text: `${formatMinutes(left)} left`, tone: clock.warn ? "warn" : "running" };
  }
}

export function SlaChip({ label, clock }: { label?: string; clock: TSLAClock | undefined }) {
  const view = clockView(clock);
  if (!view) return null;
  return (
    <span
      className={cn("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-12 whitespace-nowrap", TONE[view.tone])}
      title={
        clock?.target_minutes !== undefined
          ? `Target ${formatMinutes(clock.target_minutes)} of working time, used ${formatMinutes(clock.used_minutes)}`
          : undefined
      }
    >
      {label && <span className="opacity-80">{label}:</span>}
      {view.text}
    </span>
  );
}

/** Jira-style "Time to first response: 2h left" chips for the work item detail sidebar. Renders nothing outside a desk. */
export function SlaChips({
  workspaceSlug,
  projectId,
  issueId,
}: {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
}) {
  const desk = useSupportDesk(workspaceSlug, projectId);
  const { data } = useSWR(
    desk ? ["support-issue-ticket", workspaceSlug, issueId] : null,
    () => supportService.issueTicket(workspaceSlug, issueId),
    { refreshInterval: 60_000 }
  );
  const sla = data?.ticket?.sla;
  if (!sla || (sla.first_response.status === "none" && sla.resolution.status === "none")) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <SlaChip label="Time to first response" clock={sla.first_response} />
      <SlaChip label="Time to resolution" clock={sla.resolution} />
    </div>
  );
}

/** One quiet SLA chip for a work item list row. Only support desks render it; one request per project, shared by every row. */
export function SlaRowChip({
  workspaceSlug,
  projectId,
  issueId,
}: {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
}) {
  const desk = useSupportDesk(workspaceSlug, projectId);
  const { data } = useSWR(
    desk ? ["sla-project", workspaceSlug, projectId] : null,
    () => supportService.slaForProject(workspaceSlug, projectId),
    { refreshInterval: 60_000, revalidateOnFocus: false }
  );
  const sla = data?.[issueId];
  if (!sla) return null;
  // The clock that matters now: an unanswered first response, otherwise the resolution clock.
  const clock =
    sla.first_response.status === "running" || sla.first_response.status === "breached"
      ? sla.first_response
      : sla.resolution;
  return <SlaChip clock={clock} />;
}
