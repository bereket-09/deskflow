/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { cn } from "@plane/utils";
import type { TReportMetric, TSprintStatus } from "@/services/reports.service";

export function formatShortDate(dateStr: string | null | undefined): string {
  if (!dateStr) return "—";
  const d = new Date(dateStr.length === 10 ? `${dateStr}T00:00:00Z` : dateStr);
  if (Number.isNaN(d.getTime())) return dateStr;
  return d.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

export function formatMetricValue(value: number | null | undefined, metric: TReportMetric): string {
  if (value === null || value === undefined) return "—";
  if (metric === "time") {
    const mins = Math.round(value);
    if (mins === 0) return "0m";
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    if (h === 0) return `${m}m`;
    return m > 0 ? `${h}h ${m}m` : `${h}h`;
  }
  if (metric === "count") return String(Math.round(value));
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

const STATUS_STYLE: Record<TSprintStatus, string> = {
  active: "bg-accent-subtle text-accent-primary border-subtle",
  planned: "bg-layer-2 text-secondary border-subtle",
  closed: "bg-success-subtle text-success-primary border-subtle",
};

const STATUS_LABEL: Record<TSprintStatus, string> = {
  active: "Active",
  planned: "Planned",
  closed: "Closed",
};

export function SprintStatusBadge({ status }: { status: TSprintStatus }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 text-11 font-medium",
        STATUS_STYLE[status] ?? STATUS_STYLE.planned
      )}
    >
      {STATUS_LABEL[status] ?? status}
    </span>
  );
}

export function KpiCard({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "default" | "accent" | "success" | "danger";
}) {
  const toneClass = {
    default: "text-primary",
    accent: "text-accent-primary",
    success: "text-success-primary",
    danger: "text-warning-primary",
  }[tone];

  return (
    <div className="rounded-lg border border-subtle bg-surface-1 px-4 py-3">
      <div className="text-11 font-medium tracking-wide text-tertiary uppercase">{label}</div>
      <div className={cn("mt-1 text-20 font-semibold tabular-nums", toneClass)}>{value}</div>
      {hint && <div className="mt-0.5 text-11 text-tertiary">{hint}</div>}
    </div>
  );
}

export function ReportCard({
  title,
  subtitle,
  actions,
  children,
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-lg border border-subtle bg-surface-1">
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle px-4 py-3">
          <div>
            {title && <h3 className="text-13 font-semibold text-primary">{title}</h3>}
            {subtitle && <p className="text-12 text-tertiary">{subtitle}</p>}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function SelectControl(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...props}
      className={cn(
        "h-8 rounded-md border border-subtle bg-surface-1 px-2.5 pr-7 text-13 text-primary outline-none focus:border-accent-strong",
        props.className
      )}
    />
  );
}

export function SegmentedControl<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="inline-flex h-8 items-center rounded-md border border-subtle bg-layer-1 p-0.5">
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            onClick={() => onChange(opt.value)}
            className={cn(
              "h-6.5 rounded px-2.5 text-12 font-medium transition-colors",
              active ? "shadow-xs bg-surface-1 text-primary" : "text-secondary hover:text-primary"
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

export function ReportEmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-subtle bg-surface-1 px-6 py-14 text-center">
      <div className="text-14 font-semibold text-primary">{title}</div>
      <p className="mt-1 max-w-md text-13 text-tertiary">{body}</p>
    </div>
  );
}

export function ChartLoadingSkeleton() {
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[0, 1, 2, 3].map((k) => (
          <div key={k} className="h-20 animate-pulse rounded-lg border border-subtle bg-layer-1" />
        ))}
      </div>
      <div className="h-80 animate-pulse rounded-lg border border-subtle bg-layer-1" />
    </div>
  );
}
