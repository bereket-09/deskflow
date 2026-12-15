/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { useProjectEstimates } from "@/hooks/store/estimates";
import { cn } from "@plane/utils";
import type { TReportMetric } from "@/services/reports.service";
import { reportsService } from "@/services/reports.service";
import { BurndownReport } from "./burndown-report";
import { CreatedVsResolvedReport } from "./created-vs-resolved-report";
import { ControlChartReport } from "./control-chart-report";
import { CumulativeFlowReport } from "./cumulative-flow-report";
import { SprintReport } from "./sprint-report";
import { SelectControl, SegmentedControl, SprintStatusBadge } from "./ui";
import { TimeInStatusReport } from "./time-in-status-report";
import { VelocityReport } from "./velocity-report";

export type TReportKind =
  | "burndown"
  | "sprint-report"
  | "velocity"
  | "created-vs-resolved"
  | "cumulative-flow"
  | "control-chart"
  | "time-in-status";

const REPORTS: {
  id: TReportKind;
  label: string;
  description: string;
  usesSprint: boolean;
}[] = [
  {
    id: "burndown",
    label: "Burndown chart",
    description: "Remaining work vs ideal guideline",
    usesSprint: true,
  },
  {
    id: "sprint-report",
    label: "Sprint report",
    description: "Completed, open & scope changes",
    usesSprint: true,
  },
  {
    id: "velocity",
    label: "Velocity chart",
    description: "Committed vs completed per sprint",
    usesSprint: false,
  },
  {
    id: "created-vs-resolved",
    label: "Created vs resolved",
    description: "New inflow vs resolution pace",
    usesSprint: false,
  },
  {
    id: "cumulative-flow",
    label: "Cumulative flow",
    description: "State distribution & WIP trends",
    usesSprint: false,
  },
  {
    id: "control-chart",
    label: "Control chart",
    description: "Cycle time of resolved items",
    usesSprint: false,
  },
  {
    id: "time-in-status",
    label: "Time in status",
    description: "How long items sit in each status",
    usesSprint: false,
  },
];

export function ReportsPage({
  workspaceSlug: slugProp,
  projectId: projectIdProp,
}: {
  workspaceSlug?: string;
  projectId?: string;
}) {
  const params = useParams();
  const workspaceSlug = slugProp ?? params.workspaceSlug?.toString() ?? "";
  const projectId = projectIdProp ?? params.projectId?.toString() ?? "";

  // deep links from a sprint: ?sprint=<id>&report=sprint-report
  const searchParams = useSearchParams();
  const reportParam = searchParams?.get("report") as TReportKind | null;
  const [activeReport, setActiveReport] = useState<TReportKind>(
    reportParam && REPORTS.some((r) => r.id === reportParam) ? reportParam : "burndown"
  );
  const [selectedSprintId, setSelectedSprintId] = useState<string>(searchParams?.get("sprint") ?? "");
  const [chosenMetric, setMetric] = useState<TReportMetric | null>(null);
  // Story points when the project uses them, otherwise item count (Jira does the same)
  const { areEstimateEnabledByProjectId } = useProjectEstimates();
  const metric: TReportMetric =
    chosenMetric ?? (projectId && areEstimateEnabledByProjectId(projectId) ? "points" : "count");

  const { data: sprintsData } = useSWR(
    workspaceSlug && projectId ? ["report-sprints", workspaceSlug, projectId] : null,
    () => reportsService.sprints(workspaceSlug, projectId)
  );

  const sprints = useMemo(() => sprintsData?.sprints ?? [], [sprintsData]);

  useEffect(() => {
    if (sprints.length === 0) return;
    if (selectedSprintId && sprints.some((s) => s.id === selectedSprintId)) return;
    const preferred =
      sprints.find((s) => s.status === "active") ?? sprints.find((s) => s.status === "closed") ?? sprints[0];
    if (preferred) setSelectedSprintId(preferred.id);
  }, [sprints, selectedSprintId]);

  const currentMeta = REPORTS.find((r) => r.id === activeReport) ?? REPORTS[0];
  const currentSprint = sprints.find((s) => s.id === selectedSprintId);

  return (
    <div className="flex h-full min-h-0 flex-col md:flex-row">
      <aside className="shrink-0 border-b border-subtle bg-surface-1 p-3 md:w-64 md:border-r md:border-b-0 md:p-4">
        <div className="tracking-wider mb-2 hidden px-2 text-11 font-semibold text-tertiary uppercase md:block">
          Agile reports
        </div>
        <nav className="flex gap-1.5 overflow-x-auto md:flex-col">
          {REPORTS.map((rep) => {
            const active = rep.id === activeReport;
            return (
              <button
                key={rep.id}
                type="button"
                onClick={() => setActiveReport(rep.id)}
                className={cn(
                  "flex shrink-0 flex-col items-start rounded-md px-3 py-2 text-left transition-colors",
                  active ? "bg-accent-subtle text-accent-primary" : "text-secondary hover:bg-layer-1 hover:text-primary"
                )}
              >
                <span className="text-13 font-medium">{rep.label}</span>
                <span className="hidden text-11 text-tertiary md:block">{rep.description}</span>
              </button>
            );
          })}
        </nav>
      </aside>

      <main className="flex-1 overflow-y-auto p-5 md:p-6">
        <div className="mx-auto flex max-w-6xl flex-col gap-5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-subtle pb-4">
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-18 font-semibold text-primary">{currentMeta.label}</h1>
                {currentMeta.usesSprint && currentSprint && <SprintStatusBadge status={currentSprint.status} />}
              </div>
              <p className="text-13 text-tertiary">{currentMeta.description}</p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {currentMeta.usesSprint && (
                <SelectControl
                  aria-label="Sprint"
                  value={selectedSprintId}
                  onChange={(e) => setSelectedSprintId(e.target.value)}
                  className="min-w-48"
                >
                  {sprints.length === 0 ? (
                    <option value="">No sprints</option>
                  ) : (
                    sprints.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.status})
                      </option>
                    ))
                  )}
                </SelectControl>
              )}
              {activeReport === "burndown" && (
                <SegmentedControl
                  value={metric}
                  onChange={setMetric}
                  options={[
                    { value: "points", label: "Points" },
                    { value: "count", label: "Count" },
                    { value: "time", label: "Time" },
                  ]}
                />
              )}
            </div>
          </div>

          {activeReport === "burndown" && (
            <BurndownReport
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              sprintId={selectedSprintId}
              metric={metric}
            />
          )}
          {activeReport === "sprint-report" && (
            <SprintReport workspaceSlug={workspaceSlug} projectId={projectId} sprintId={selectedSprintId} />
          )}
          {activeReport === "velocity" && <VelocityReport workspaceSlug={workspaceSlug} projectId={projectId} />}
          {activeReport === "created-vs-resolved" && (
            <CreatedVsResolvedReport workspaceSlug={workspaceSlug} projectId={projectId} />
          )}
          {activeReport === "control-chart" && (
            <ControlChartReport workspaceSlug={workspaceSlug} projectId={projectId} />
          )}
          {activeReport === "time-in-status" && (
            <TimeInStatusReport workspaceSlug={workspaceSlug} projectId={projectId} />
          )}
          {activeReport === "cumulative-flow" && (
            <CumulativeFlowReport workspaceSlug={workspaceSlug} projectId={projectId} />
          )}
        </div>
      </main>
    </div>
  );
}
