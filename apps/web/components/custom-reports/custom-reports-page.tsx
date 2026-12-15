/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { JqlEditor } from "@/components/jql/jql-editor";
import { EmptyState, Field, SelectInput, TextArea, TextInput, errorText } from "@/components/support/ui";
import { useProject } from "@/hooks/store/use-project";
import type { TReportConfig, TReportResult, TSavedReport } from "@/services/custom-reports.service";
import { customReportsService } from "@/services/custom-reports.service";
import { jqlService } from "@/services/jql.service";
import { ChartView, TableView, csvOf } from "./report-charts";
import { ReportScheduleModal } from "./report-schedule-modal";

const BLANK: TReportConfig = { kind: "chart", jql: "", group_by: "state", metric: "count", chart: "bar" };
const TABLE_DEFAULT = ["key", "name", "state", "priority", "assignees"];

const EXAMPLES = [
  { name: "Score", formula: 'IF(priority = "urgent", 10, 1)' },
  { name: "Age (days)", formula: "DATEDIFF(TODAY(), created_at)" },
  { name: "Sub-item estimate", formula: "SUM(children.estimate)" },
];

export const CustomReportsPage = observer(function CustomReportsPage() {
  const { workspaceSlug } = useParams<{ workspaceSlug: string }>();
  const slug = workspaceSlug ?? "";
  const { joinedProjectIds, getProjectById } = useProject();
  const { data: reports, mutate } = useSWR(["custom-reports", slug], () => customReportsService.list(slug));
  const { data: catalogue } = useSWR(["report-catalogue", slug], () => customReportsService.catalogue(slug), {
    revalidateOnFocus: false,
  });
  const { data: jqlFields } = useSWR(["jql-fields", slug], () => jqlService.fields(slug), { revalidateOnFocus: false });

  const [current, setCurrent] = useState<TSavedReport | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<"private" | "shared">("private");
  const [scheduling, setScheduling] = useState(false);
  const [project, setProject] = useState("");
  const [cfg, setCfg] = useState<TReportConfig>(BLANK);
  const [result, setResult] = useState<TReportResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formulaErrors, setFormulaErrors] = useState<Record<number, string>>({});

  const owned = !current || current.is_owner;
  const set = (patch: Partial<TReportConfig>) => setCfg((c) => ({ ...c, ...patch }));

  const run = async (config: TReportConfig = cfg, proj: string = project) => {
    setRunning(true);
    setError(null);
    try {
      setResult(await customReportsService.run(slug, config, proj || null));
    } catch (err) {
      setResult(null);
      setError(errorText(err));
    } finally {
      setRunning(false);
    }
  };

  const open = (r: TSavedReport | null) => {
    setCurrent(r);
    setName(r?.name ?? "");
    setDescription(r?.description ?? "");
    setVisibility(r?.visibility ?? "private");
    setProject(r?.project ?? "");
    const c = r?.config ?? BLANK;
    setCfg(c);
    setResult(null);
    setError(null);
    if (r) void run(c, r.project ?? "");
  };

  const save = async (asNew = false) => {
    try {
      const body = { name: name.trim(), description, config: cfg, visibility };
      const saved =
        current && !asNew
          ? await customReportsService.update(slug, current.id, body)
          : await customReportsService.create(slug, { ...body, project: project || null });
      setCurrent(saved);
      await mutate();
      setToast({ type: "success", title: "Report saved", message: saved.name });
    } catch (err) {
      setToast({ type: "error", title: "Report not saved", message: errorText(err) });
    }
  };

  const remove = async () => {
    if (!current || !window.confirm(`Delete the report "${current.name}"?`)) return;
    try {
      await customReportsService.remove(slug, current.id);
      await mutate();
      open(null);
    } catch (err) {
      setToast({ type: "error", title: "Could not delete", message: errorText(err) });
    }
  };

  // Check formulas while typing (debounced)
  useEffect(() => {
    if (cfg.kind !== "table") return;
    const t = setTimeout(async () => {
      const next: Record<number, string> = {};
      await Promise.all(
        (cfg.formulas ?? []).map(async (f, i) => {
          if (!f.formula.trim()) return;
          const res = await customReportsService.checkFormula(slug, f.formula).catch(() => null);
          if (res && !res.valid && res.error) next[i] = res.error;
        })
      );
      setFormulaErrors(next);
    }, 400);
    return () => clearTimeout(t);
  }, [cfg.formulas, cfg.kind, slug]);

  const columns = cfg.columns ?? TABLE_DEFAULT;
  const allColumns = useMemo(() => [...(catalogue?.columns ?? []), ...(catalogue?.custom_fields ?? [])], [catalogue]);
  const groupOptions = useMemo(
    () => [
      ...(catalogue?.groups ?? []),
      ...(catalogue?.custom_fields ?? []).filter((f) => f.field_type === "select" || f.field_type === "multi_select"),
    ],
    [catalogue]
  );
  const sortable = [...columns, ...(cfg.formulas ?? []).filter((f) => f.name).map((f) => `formula:${f.name}`)];

  const download = () => {
    if (result?.kind !== "table") return;
    const url = URL.createObjectURL(new Blob([csvOf(result)], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${name || "report"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="grid min-h-0 grid-cols-[14rem_1fr] gap-8">
      <aside className="flex flex-col gap-1">
        <Button variant="primary" size="md" stretch="auto" onClick={() => open(null)} label="New report" />
        {(reports ?? []).map((r) => (
          <button
            key={r.id}
            type="button"
            onClick={() => open(r)}
            className={`rounded-md px-2.5 py-1.5 text-left text-13 hover:bg-layer-transparent-hover ${current?.id === r.id ? "bg-layer-transparent-hover font-medium text-primary" : "text-secondary"}`}
          >
            <span className="block truncate">{r.name}</span>
            <span className="block truncate text-11 text-tertiary">
              {r.config.kind === "table" ? "Table" : "Chart"} · {r.visibility === "shared" ? "Shared" : "Private"}
              {r.is_owner ? "" : ` · ${r.owner.display_name}`}
            </span>
          </button>
        ))}
        {reports && reports.length === 0 && <p className="px-2 text-12 text-tertiary">No saved reports.</p>}
      </aside>

      <div className="flex min-w-0 flex-col gap-5">
        <div className="grid grid-cols-[1fr_12rem_10rem] gap-3">
          <Field label="Name">
            <TextInput
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Open bugs by assignee"
              disabled={!owned}
            />
          </Field>
          <Field label="Scope">
            <SelectInput value={project} onChange={(e) => setProject(e.target.value)} disabled={!!current}>
              <option value="">All my projects</option>
              {(joinedProjectIds ?? []).map((id) => (
                <option key={id} value={id}>
                  {getProjectById(id)?.name ?? id}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field label="Visible to">
            <SelectInput
              value={visibility}
              onChange={(e) => setVisibility(e.target.value as "private" | "shared")}
              disabled={!owned}
            >
              <option value="private">Only me</option>
              <option value="shared">{project ? "Project members" : "Everyone"}</option>
            </SelectInput>
          </Field>
        </div>
        <Field label="Notes">
          <TextArea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="min-h-12"
            disabled={!owned}
          />
        </Field>

        <div className="flex gap-2">
          {(["chart", "table"] as const).map((k) => (
            <button
              key={k}
              type="button"
              disabled={!owned}
              onClick={() => {
                set(
                  k === "chart"
                    ? {
                        kind: k,
                        group_by: cfg.group_by ?? "state",
                        metric: cfg.metric ?? "count",
                        chart: cfg.chart ?? "bar",
                      }
                    : { kind: k, columns: cfg.columns ?? TABLE_DEFAULT, formulas: cfg.formulas ?? [] }
                );
                setResult(null);
              }}
              className={`rounded-md px-3 py-1 text-13 ${cfg.kind === k ? "bg-accent-subtle text-accent-primary" : "text-secondary hover:bg-layer-transparent-hover"}`}
            >
              {k === "chart" ? "Chart" : "Table with formulas"}
            </button>
          ))}
        </div>

        <Field label="Filter (JQL)" hint="Leave empty for every item in scope.">
          <JqlEditor
            workspaceSlug={slug}
            value={cfg.jql}
            onChange={(v) => set({ jql: v })}
            onSubmit={() => void run()}
            fields={jqlFields?.fields ?? []}
            placeholder="e.g. type = Bug AND status != Done"
          />
        </Field>

        {cfg.kind === "chart" ? (
          <div className="grid grid-cols-3 gap-3">
            <Field label="Group by">
              <SelectInput value={cfg.group_by} onChange={(e) => set({ group_by: e.target.value })}>
                {groupOptions.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.label}
                  </option>
                ))}
              </SelectInput>
            </Field>
            <Field label="Measure">
              <SelectInput
                value={cfg.metric}
                onChange={(e) => set({ metric: e.target.value as TReportConfig["metric"] })}
              >
                <option value="count">Number of items</option>
                <option value="sum_estimate">Sum of estimates</option>
                <option value="sum_time_hours">Time logged (hours)</option>
              </SelectInput>
            </Field>
            <Field label="Chart">
              <SelectInput value={cfg.chart} onChange={(e) => set({ chart: e.target.value as TReportConfig["chart"] })}>
                <option value="bar">Bar</option>
                <option value="pie">Pie</option>
                <option value="line">Line</option>
                <option value="table">Table</option>
              </SelectInput>
            </Field>
          </div>
        ) : (
          <>
            <Field label="Columns">
              <div className="flex flex-wrap gap-1.5">
                {allColumns.map((c) => {
                  const on = columns.includes(c.id);
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => set({ columns: on ? columns.filter((x) => x !== c.id) : [...columns, c.id] })}
                      className={`rounded-full border px-2 py-0.5 text-12 ${on ? "border-accent-strong bg-accent-subtle text-accent-primary" : "border-subtle text-secondary hover:bg-layer-transparent-hover"}`}
                    >
                      {c.label}
                    </button>
                  );
                })}
              </div>
            </Field>
            <div className="flex flex-col gap-2">
              <span className="text-12 font-medium text-secondary">Computed columns</span>
              {(cfg.formulas ?? []).map((f, i) => (
                // oxlint-disable-next-line react/no-array-index-key -- computed columns have no stable id; rows are edited positionally
                <div key={i} className="grid grid-cols-[12rem_1fr_auto] items-start gap-2">
                  <TextInput
                    value={f.name}
                    placeholder="Column name"
                    onChange={(e) =>
                      set({
                        // oxlint-disable-next-line oxc/no-map-spread -- copies only the one edited row; the rest are returned as-is
                        formulas: (cfg.formulas ?? []).map((x, j) => (j === i ? { ...x, name: e.target.value } : x)),
                      })
                    }
                  />
                  <div>
                    <TextInput
                      value={f.formula}
                      className="font-mono"
                      placeholder="estimate * 2"
                      onChange={(e) =>
                        set({
                          // oxlint-disable-next-line oxc/no-map-spread -- copies only the one edited row; the rest are returned as-is
                          formulas: (cfg.formulas ?? []).map((x, j) =>
                            j === i ? { ...x, formula: e.target.value } : x
                          ),
                        })
                      }
                    />
                    {formulaErrors[i] && <p className="mt-0.5 text-11 text-danger-primary">{formulaErrors[i]}</p>}
                  </div>
                  <Button
                    stretch="auto"
                    variant="ghost"
                    size="sm"
                    onClick={() => set({ formulas: (cfg.formulas ?? []).filter((_, j) => j !== i) })}
                    label="Remove"
                  />
                </div>
              ))}
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  stretch="auto"
                  variant="secondary"
                  size="sm"
                  onClick={() => set({ formulas: [...(cfg.formulas ?? []), { name: "", formula: "" }] })}
                  label="Add computed column"
                />
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex.name}
                    type="button"
                    className="text-12 text-tertiary hover:text-primary"
                    onClick={() => set({ formulas: [...(cfg.formulas ?? []), ex] })}
                  >
                    + {ex.name}
                  </button>
                ))}
              </div>
              <p className="text-11 text-tertiary">
                Arithmetic, comparisons, IF(), AND/OR/NOT, DATEDIFF(end, start, "days"), SUM/AVG/MIN/MAX/COUNT over
                sub-items with children.estimate, ROUND, COALESCE, CONCAT. Use {"{Field name}"} for names with spaces.
              </p>
            </div>
            <div className="grid grid-cols-[1fr_8rem] gap-3">
              <Field label="Sort by">
                <SelectInput value={cfg.sort ?? ""} onChange={(e) => set({ sort: e.target.value })}>
                  <option value="">Default order</option>
                  {sortable.map((id) => (
                    <option key={id} value={id}>
                      {id.startsWith("formula:") ? id.slice(8) : (allColumns.find((c) => c.id === id)?.label ?? id)}
                    </option>
                  ))}
                </SelectInput>
              </Field>
              <Field label="Order">
                <SelectInput
                  value={cfg.desc ? "desc" : "asc"}
                  onChange={(e) => set({ desc: e.target.value === "desc" })}
                >
                  <option value="asc">Ascending</option>
                  <option value="desc">Descending</option>
                </SelectInput>
              </Field>
            </div>
          </>
        )}

        <div className="flex items-center gap-2">
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            onClick={() => void run()}
            disabled={running}
            label={running ? "Running" : "Run"}
          />
          {owned && (
            <Button
              size="md"
              stretch="auto"
              variant="secondary"
              onClick={() => void save(false)}
              disabled={!name.trim()}
              label={current ? "Save changes" : "Save report"}
            />
          )}
          {current && (
            <Button
              size="md"
              stretch="auto"
              variant="secondary"
              onClick={() => void save(true)}
              disabled={!name.trim()}
              label="Save as new"
            />
          )}
          {result?.kind === "table" && (
            <Button size="md" stretch="auto" variant="ghost" onClick={download} label="Export CSV" />
          )}
          {current?.is_owner && (
            <Button
              size="md"
              stretch="auto"
              variant="ghost"
              onClick={() => setScheduling(true)}
              label="Schedule email"
            />
          )}
          {current?.is_owner && (
            <Button size="md" stretch="auto" variant="ghost" onClick={() => void remove()} label="Delete" />
          )}
        </div>

        {scheduling && current && (
          <ReportScheduleModal
            slug={slug}
            reportId={current.id}
            reportName={current.name}
            onClose={() => setScheduling(false)}
          />
        )}
        {error && <p className="text-13 text-danger-primary">{error}</p>}
        {result ? (
          <div>
            {result.kind === "chart" ? (
              <>
                <p className="mb-3 text-12 text-tertiary">{result.total_items} items</p>
                <ChartView result={result} />
              </>
            ) : (
              <TableView result={result} />
            )}
          </div>
        ) : (
          !error && (
            <EmptyState
              title="Pick what to measure, then run"
              body="Charts group items by a field. Tables list items and can add computed columns."
            />
          )
        )}
      </div>
    </div>
  );
});
