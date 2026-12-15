/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { cn } from "@plane/utils";
import type { TSLATier, TTicketChannel } from "@/services/support.service";

export const PRIORITY_OPTIONS = [
  { value: "urgent", label: "P1 · Critical" },
  { value: "high", label: "P2 · High" },
  { value: "medium", label: "P3 · Normal" },
  { value: "low", label: "P4 · Low" },
];

const PRIORITY_STYLE: Record<string, string> = {
  P1: "bg-danger-subtle text-danger-primary border-danger-strong",
  P2: "bg-warning-subtle text-warning-primary border-subtle",
  P3: "bg-accent-subtle text-accent-primary border-subtle",
  P4: "bg-layer-2 text-secondary border-subtle",
};

export function PriorityBadge({ label }: { label: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 min-w-8 items-center justify-center rounded border px-1.5 text-11 font-semibold",
        PRIORITY_STYLE[label] ?? "border-subtle bg-layer-2 text-tertiary"
      )}
    >
      {label}
    </span>
  );
}

const TIER_STYLE: Record<TSLATier, string> = {
  enterprise: "bg-accent-subtle text-accent-primary",
  premium: "bg-success-subtle text-success-primary",
  standard: "bg-layer-2 text-secondary",
};

export function TierBadge({ tier }: { tier: TSLATier | null | undefined }) {
  if (!tier) return null;
  return <span className={cn("rounded px-1.5 py-0.5 text-11 font-medium capitalize", TIER_STYLE[tier])}>{tier}</span>;
}

const CHANNEL_LABEL: Record<TTicketChannel, string> = {
  portal: "Portal",
  email: "Email",
  phone: "Phone",
  chat: "Chat",
  agent: "Team",
};

export function ChannelTag({ channel }: { channel: TTicketChannel }) {
  return <span className="text-11 text-tertiary">{CHANNEL_LABEL[channel] ?? channel}</span>;
}

export function timeAgo(value: string | null | undefined) {
  if (!value) return "—";
  const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000);
  const units: [number, string][] = [
    [60, "s"],
    [60, "m"],
    [24, "h"],
    [7, "d"],
    [4.35, "w"],
    [12, "mo"],
  ];
  let amount = Math.max(seconds, 0);
  let unit = "s";
  for (const [step, name] of units) {
    unit = name;
    if (amount < step) break;
    amount = Math.floor(amount / step);
  }
  return amount === 0 && unit === "s" ? "just now" : `${amount}${unit} ago`;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-12 font-medium text-secondary">{label}</span>
      {children}
      {hint && <span className="text-11 text-tertiary">{hint}</span>}
    </label>
  );
}

const control =
  "h-8 w-full rounded-md border border-subtle bg-surface-1 px-2.5 text-13 text-primary outline-none placeholder:text-placeholder focus:border-accent-strong";

export function TextInput(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cn(control, props.className)} />;
}

export function TextArea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cn(control, "h-auto min-h-24 py-2", props.className)} />;
}

export function SelectInput(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cn(control, "pr-7", props.className)} />;
}

export function Checkbox({
  checked,
  onChange,
  label,
  hint,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  hint?: string;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2">
      <input
        type="checkbox"
        className="mt-0.5 size-4 accent-[var(--color-accent-primary,#3f76ff)]"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span className="flex flex-col">
        <span className="text-13 text-primary">{label}</span>
        {hint && <span className="text-11 text-tertiary">{hint}</span>}
      </span>
    </label>
  );
}

export function Card({ title, actions, children }: { title?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-subtle bg-surface-1">
      {(title || actions) && (
        <header className="flex items-center justify-between border-b border-subtle px-4 py-2.5">
          <h3 className="text-13 font-semibold text-primary">{title}</h3>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-subtle px-6 py-12 text-center">
      <p className="text-14 font-medium text-primary">{title}</p>
      {body && <p className="max-w-md text-13 text-tertiary">{body}</p>}
      {action}
    </div>
  );
}

export function Modal({
  open,
  title,
  onClose,
  children,
  footer,
  wide,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-30 flex items-start justify-center bg-black/40 px-4 pt-[10vh]"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
      onKeyDown={(e) => e.key === "Escape" && onClose()}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={cn("shadow-xl w-full rounded-lg border border-subtle bg-surface-1", wide ? "max-w-2xl" : "max-w-lg")}
      >
        <header className="border-b border-subtle px-5 py-3">
          <h2 className="text-15 font-semibold text-primary">{title}</h2>
        </header>
        <div className="flex max-h-[65vh] flex-col gap-3 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="flex justify-end gap-2 border-t border-subtle px-5 py-3">{footer}</footer>}
      </div>
    </div>
  );
}

export function errorText(err: unknown): string {
  if (!err) return "Something went wrong";
  if (typeof err === "string") return err;
  if (typeof err === "object") {
    const obj = err as Record<string, unknown>;
    if (typeof obj.error === "string") return obj.error;
    const first = Object.entries(obj)[0];
    if (first) {
      const [field, value] = first;
      const msg = Array.isArray(value) ? value[0] : value;
      return field === "non_field_errors" ? String(msg) : `${field.replace(/_/g, " ")}: ${String(msg)}`;
    }
  }
  return "Something went wrong";
}
