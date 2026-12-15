/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TChartResult, TTableResult } from "@/services/custom-reports.service";

const COLORS = ["#3F76FF", "#6B7280", "#16A34A", "#0EA5E9", "#8B5CF6", "#F59E0B", "#14B8A6", "#94A3B8"];

const fmt = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(2));

function BarChart({ groups }: { groups: TChartResult["groups"] }) {
  const max = Math.max(...groups.map((g) => g.value), 1);
  return (
    <ul className="flex flex-col gap-1.5">
      {groups.map((g) => (
        <li key={g.key} className="grid grid-cols-[10rem_1fr_3.5rem] items-center gap-3 text-13">
          <span className="truncate text-secondary" title={g.label}>
            {g.label}
          </span>
          <span className="h-4 rounded-sm bg-layer-1">
            <span
              className="block h-4 rounded-sm"
              style={{ width: `${(g.value / max) * 100}%`, background: COLORS[0] }}
            />
          </span>
          <span className="text-right text-primary tabular-nums">{fmt(g.value)}</span>
        </li>
      ))}
    </ul>
  );
}

function PieChart({ groups }: { groups: TChartResult["groups"] }) {
  const total = groups.reduce((s, g) => s + g.value, 0) || 1;
  let angle = -Math.PI / 2;
  const R = 70;
  return (
    <div className="flex items-center gap-8">
      <svg viewBox="-80 -80 160 160" className="size-48 shrink-0">
        {groups.length === 1 ? (
          <circle r={R} fill={COLORS[0]} />
        ) : (
          groups.map((g, i) => {
            const sweep = (g.value / total) * Math.PI * 2;
            const [x1, y1] = [Math.cos(angle) * R, Math.sin(angle) * R];
            angle += sweep;
            const [x2, y2] = [Math.cos(angle) * R, Math.sin(angle) * R];
            return (
              <path
                key={g.key}
                d={`M0 0 L${x1} ${y1} A${R} ${R} 0 ${sweep > Math.PI ? 1 : 0} 1 ${x2} ${y2} Z`}
                fill={COLORS[i % COLORS.length]}
                stroke="white"
                strokeWidth={1}
              />
            );
          })
        )}
      </svg>
      <ul className="flex flex-col gap-1 text-13">
        {groups.map((g, i) => (
          <li key={g.key} className="flex items-center gap-2">
            <span className="size-2.5 rounded-sm" style={{ background: COLORS[i % COLORS.length] }} />
            <span className="text-secondary">{g.label}</span>
            <span className="text-primary tabular-nums">
              {fmt(g.value)} ({Math.round((g.value / total) * 100)}%)
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function LineChart({ groups }: { groups: TChartResult["groups"] }) {
  const max = Math.max(...groups.map((g) => g.value), 1);
  const W = 640;
  const H = 180;
  const step = groups.length > 1 ? W / (groups.length - 1) : 0;
  const pts = groups.map((g, i) => [i * step, H - (g.value / max) * H] as const);
  return (
    <div>
      <svg viewBox={`-10 -10 ${W + 20} ${H + 20}`} className="h-48 w-full">
        <line x1={0} y1={H} x2={W} y2={H} stroke="#E5E7EB" />
        <polyline fill="none" stroke={COLORS[0]} strokeWidth={2} points={pts.map((p) => p.join(",")).join(" ")} />
        {pts.map(([x, y], i) => (
          // oxlint-disable-next-line react/no-array-index-key -- key is the stable groups[i].key; the index only pairs each point with its group
          <circle key={groups[i].key} cx={x} cy={y} r={3} fill={COLORS[0]}>
            <title>{`${groups[i].label}: ${fmt(groups[i].value)}`}</title>
          </circle>
        ))}
      </svg>
      <div className="flex justify-between text-11 text-tertiary">
        <span>{groups[0]?.label}</span>
        <span>{groups[groups.length - 1]?.label}</span>
      </div>
    </div>
  );
}

export function ChartView({ result }: { result: TChartResult }) {
  if (result.groups.length === 0) return <p className="text-13 text-tertiary">No items match.</p>;
  if (result.chart === "pie") return <PieChart groups={result.groups} />;
  if (result.chart === "line") return <LineChart groups={result.groups} />;
  if (result.chart === "table")
    return (
      <table className="w-full max-w-md text-left text-13">
        <tbody className="divide-y divide-subtle">
          {result.groups.map((g) => (
            <tr key={g.key}>
              <td className="py-1.5 text-secondary">{g.label}</td>
              <td className="py-1.5 text-right text-primary tabular-nums">{fmt(g.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  return <BarChart groups={result.groups} />;
}

const esc = (v: unknown) => {
  let s = v === null || v === undefined ? "" : String(v);
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; // keep spreadsheets from running a cell as a formula
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

export function csvOf(result: TTableResult) {
  return [
    result.columns.map((c) => esc(c.label)).join(","),
    ...result.rows.map((r) => result.columns.map((c) => esc(r.cells[c.id])).join(",")),
  ].join("\n");
}

export function TableView({ result }: { result: TTableResult }) {
  if (result.rows.length === 0) return <p className="text-13 text-tertiary">No items match.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-13">
        <thead className="text-12 text-tertiary">
          <tr>
            {result.columns.map((c) => (
              <th
                key={c.id}
                className={`py-1.5 pr-4 font-medium whitespace-nowrap ${c.type === "formula" ? "text-accent-primary" : ""}`}
              >
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-subtle">
          {result.rows.map((r) => (
            <tr key={r.id}>
              {result.columns.map((c) => (
                <td key={c.id} className="max-w-80 truncate py-1.5 pr-4 text-primary" title={r.errors[c.id]}>
                  {r.errors[c.id] ? (
                    <span className="text-danger-primary">#ERROR</span>
                  ) : r.cells[c.id] === null || r.cells[c.id] === undefined || r.cells[c.id] === "" ? (
                    <span className="text-tertiary">-</span>
                  ) : (
                    String(r.cells[c.id])
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-12 text-tertiary">
        {result.rows.length} of {result.total_items} items
      </p>
    </div>
  );
}
