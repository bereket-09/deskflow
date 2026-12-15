/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { cn } from "@plane/utils";

export type TPickerOption = {
  id: string;
  label: string;
  icon?: React.ReactNode;
  hint?: string;
  /** Shown greyed out with this reason */
  disabledReason?: string;
};

type Props = {
  options: TPickerOption[];
  value: string[];
  onChange: (next: string[]) => void;
  multiple?: boolean;
  placeholder?: string;
  disabled?: boolean;
  /** Render the closed button; defaults to chips of the selected labels */
  renderValue?: (selected: TPickerOption[]) => React.ReactNode;
  emptyText?: string;
  footer?: React.ReactNode;
  ariaLabel: string;
  className?: string;
  align?: "left" | "right";
};

/** Compact searchable single/multi select in the style of Jira's field pickers. */
export function FieldPicker(props: Props) {
  const {
    options,
    value,
    onChange,
    multiple = false,
    placeholder = "None",
    disabled,
    renderValue,
    emptyText = "No matches",
    footer,
    ariaLabel,
    className,
    align = "left",
  } = props;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  useEffect(() => {
    if (!open) setQuery("");
    setActive(0);
  }, [open]);

  const selected = options.filter((o) => value.includes(o.id));
  const q = query.trim().toLowerCase();
  const rows = options.filter((o) => !q || o.label.toLowerCase().includes(q));

  const pick = (option: TPickerOption) => {
    if (option.disabledReason) return;
    if (!multiple) {
      onChange(value.includes(option.id) ? [] : [option.id]);
      setOpen(false);
      return;
    }
    onChange(value.includes(option.id) ? value.filter((v) => v !== option.id) : [...value, option.id]);
  };

  return (
    <div ref={ref} className={cn("relative w-full", className)}>
      <button
        type="button"
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex min-h-8 w-full items-center gap-1 rounded-md px-2 py-1 text-left text-body-xs-regular",
          disabled ? "cursor-default" : "hover:bg-layer-1"
        )}
      >
        {selected.length === 0 ? (
          <span className="text-tertiary">{placeholder}</span>
        ) : renderValue ? (
          renderValue(selected)
        ) : (
          <span className="flex flex-wrap gap-1">
            {selected.map((o) => (
              <span
                key={o.id}
                className="inline-flex max-w-full items-center gap-1 rounded-sm border border-subtle bg-layer-1 px-1.5 py-0.5 text-primary"
              >
                {o.icon}
                <span className="truncate">{o.label}</span>
              </span>
            ))}
          </span>
        )}
      </button>
      {open && (
        <div
          className={cn(
            "shadow-lg absolute top-full z-30 mt-1 w-64 overflow-hidden rounded-lg border border-subtle bg-surface-1",
            align === "right" ? "right-0" : "left-0"
          )}
        >
          {options.length > 6 && (
            <div className="border-b border-subtle p-2">
              <input
                // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
                autoFocus
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActive(0);
                }}
                onKeyDown={(e) => {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setActive((i) => Math.min(i + 1, rows.length - 1));
                  } else if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setActive((i) => Math.max(i - 1, 0));
                  } else if (e.key === "Enter" && rows[active]) {
                    e.preventDefault();
                    pick(rows[active]);
                  } else if (e.key === "Escape") setOpen(false);
                }}
                placeholder="Search"
                aria-label={`Search ${ariaLabel}`}
                className="w-full rounded-md border border-subtle bg-surface-1 px-2 py-1 text-13 outline-none focus:border-accent-strong"
              />
            </div>
          )}
          <ul role="listbox" aria-multiselectable={multiple} className="max-h-72 overflow-y-auto py-1">
            {rows.map((o, i) => {
              const isSelected = value.includes(o.id);
              return (
                <li key={o.id} role="option" aria-selected={isSelected} aria-disabled={!!o.disabledReason}>
                  <button
                    type="button"
                    title={o.disabledReason}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => pick(o)}
                    className={cn(
                      "flex w-full items-center gap-2 px-3 py-1.5 text-left text-13",
                      o.disabledReason ? "cursor-not-allowed opacity-50" : "hover:bg-layer-1",
                      i === active && !o.disabledReason && "bg-layer-1"
                    )}
                  >
                    {multiple && (
                      <input type="checkbox" readOnly tabIndex={-1} checked={isSelected} className="size-3.5" />
                    )}
                    {o.icon}
                    <span className="min-w-0 flex-1 truncate text-primary">{o.label}</span>
                    {o.hint && <span className="shrink-0 text-11 text-tertiary">{o.hint}</span>}
                    {!multiple && isSelected && <span className="text-11 text-accent-primary">✓</span>}
                  </button>
                </li>
              );
            })}
            {rows.length === 0 && <li className="px-3 py-2 text-12 text-tertiary">{emptyText}</li>}
          </ul>
          {footer && <div className="border-t border-subtle p-2">{footer}</div>}
        </div>
      )}
    </div>
  );
}
