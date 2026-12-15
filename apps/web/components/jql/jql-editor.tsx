/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { SearchOutline } from "@makeplane/propel/icons";
import { cn } from "@plane/utils";
import type { TJqlAutocompleteItem, TJqlError, TJqlField } from "@/services/jql.service";
import { jqlService } from "@/services/jql.service";
import type { CursorContext } from "./jql-utils";
import { analyzeCursorContext, quoteJqlValue, tokenizeForHighlight } from "./jql-utils";

type Suggestion = {
  insertText: string;
  label: string;
  badge: string;
  description?: string;
  cursorBack?: number;
};

type JqlEditorProps = {
  workspaceSlug: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (value?: string) => void;
  fields: TJqlField[];
  error?: TJqlError | null;
  isLoading?: boolean;
  placeholder?: string;
};

const TOKEN_STYLE: Record<string, string> = {
  field: "text-accent-primary font-medium",
  operator: "text-warning-primary font-semibold",
  keyword: "text-purple-500 font-semibold",
  function: "text-emerald-600 dark:text-emerald-400",
  string: "text-success-primary",
  number: "text-amber-600 dark:text-amber-400",
  plain: "text-primary",
};

/** Multi-line JQL input with overlay syntax colouring, context-aware autocomplete, and position-highlighted errors. */
export function JqlEditor({
  workspaceSlug,
  value,
  onChange,
  onSubmit,
  fields,
  error,
  isLoading,
  placeholder = 'e.g. project = APP AND status = "In Progress" ORDER BY updated DESC',
}: JqlEditorProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const backdropRef = useRef<HTMLDivElement>(null);

  const [cursor, setCursor] = useState(value.length);
  const [focused, setFocused] = useState(false);
  const [popupOpen, setPopupOpen] = useState(false);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [remoteItems, setRemoteItems] = useState<TJqlAutocompleteItem[]>([]);

  const fieldNames = useMemo(() => {
    const s = new Set<string>();
    for (const f of fields) {
      s.add(f.name.toLowerCase());
      for (const a of f.aliases) s.add(a.toLowerCase());
    }
    return s;
  }, [fields]);

  const context: CursorContext = useMemo(() => analyzeCursorContext(value, cursor, fields), [value, cursor, fields]);

  // Fetch remote value suggestions when cursor is in a value position
  useEffect(() => {
    if (!focused || !popupOpen || context.kind !== "value" || !workspaceSlug) {
      setRemoteItems([]);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      jqlService
        .autocomplete(workspaceSlug, context.field.name, context.prefix)
        .then((res) => {
          if (!cancelled) setRemoteItems(res.results);
          return undefined;
        })
        .catch(() => {
          if (!cancelled) setRemoteItems([]);
        });
    }, 100);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [workspaceSlug, focused, popupOpen, context]);

  const suggestions: Suggestion[] = useMemo(() => {
    if (!popupOpen) return [];
    const p = context.prefix.toLowerCase();

    if (context.kind === "field") {
      return fields
        .filter(
          (f) =>
            (!context.sortableOnly || f.sortable) &&
            (!p || f.name.toLowerCase().includes(p) || f.label.toLowerCase().includes(p))
        )
        .slice(0, 14)
        .map((f) => ({
          insertText: `${/\s/.test(f.name) ? `"${f.name}"` : f.name} `,
          label: f.name,
          badge: "field",
          description: f.label !== f.name ? f.label : f.type,
        }));
    }

    if (context.kind === "operator") {
      return context.field.operators
        .filter((op) => !p || op.toLowerCase().includes(p))
        .map((op) => {
          if (op === "IN" || op === "NOT IN") {
            return {
              insertText: `${op} ()`,
              label: op,
              badge: "op",
              cursorBack: 1,
            };
          }
          return { insertText: `${op} `, label: op, badge: "op" };
        });
    }

    if (context.kind === "value") {
      const items: Suggestion[] = remoteItems.map((item) => {
        const isFn = item.meta === "function" || item.value.endsWith("()") || item.value.endsWith('("")');
        const insertText = isFn ? `${item.value} ` : `${quoteJqlValue(item.value)} `;
        return {
          insertText,
          label: item.label,
          badge: item.meta ?? "value",
          cursorBack: item.value.endsWith('("")') ? 3 : 0,
        };
      });
      if (!p || "empty".startsWith(p)) {
        items.push({ insertText: "EMPTY ", label: "EMPTY", badge: "keyword" });
      }
      return items.slice(0, 14);
    }

    const kws = context.inOrderBy ? ["ASC", "DESC"] : ["AND", "OR", "ORDER BY"];
    return kws
      .filter((k) => !p || k.toLowerCase().startsWith(p))
      .map((k) => ({ insertText: `${k} `, label: k, badge: "keyword" }));
  }, [popupOpen, context, fields, remoteItems]);

  useEffect(() => {
    setSelectedIdx(0);
  }, [suggestions.length, context.kind, context.prefix]);

  const syncScroll = () => {
    if (textareaRef.current && backdropRef.current) {
      backdropRef.current.scrollTop = textareaRef.current.scrollTop;
      backdropRef.current.scrollLeft = textareaRef.current.scrollLeft;
    }
  };

  // Auto-fit textarea height to content (1 to 4 lines)
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 36), 116)}px`;
    syncScroll();
  }, [value]);

  const applySuggestion = useCallback(
    (s: Suggestion) => {
      const next = value.slice(0, context.replaceStart) + s.insertText + value.slice(context.replaceEnd);
      const nextCursor = context.replaceStart + s.insertText.length - (s.cursorBack ?? 0);
      onChange(next);
      setCursor(nextCursor);
      requestAnimationFrame(() => {
        const el = textareaRef.current;
        if (el) {
          el.focus();
          el.setSelectionRange(nextCursor, nextCursor);
        }
      });
    },
    [value, context, onChange]
  );

  const tokens = useMemo(() => tokenizeForHighlight(value, fieldNames), [value, fieldNames]);

  const renderBackdrop = () => {
    if (!value) {
      return <span className="text-placeholder">{placeholder}</span>;
    }
    const errPos = error?.position;
    return tokens.map((tok) => {
      const hasErr = errPos !== undefined && errPos >= tok.start && errPos < Math.max(tok.end, tok.start + 1);
      return (
        <span
          key={`${tok.start}-${tok.end}`}
          className={cn(
            TOKEN_STYLE[tok.kind] ?? "text-primary",
            hasErr && "decoration-danger-primary rounded-xs bg-danger-subtle underline decoration-wavy"
          )}
        >
          {tok.text}
        </span>
      );
    });
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (popupOpen && suggestions.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setSelectedIdx((i) => (i + 1) % suggestions.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setSelectedIdx((i) => (i - 1 + suggestions.length) % suggestions.length);
        return;
      }
      if (e.key === "Tab") {
        e.preventDefault();
        applySuggestion(suggestions[selectedIdx]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setPopupOpen(false);
        return;
      }
      if (e.key === "Enter" && !e.shiftKey && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        applySuggestion(suggestions[selectedIdx]);
        return;
      }
    }

    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      setPopupOpen(false);
      onSubmit(value);
      return;
    }
    if (e.key === " " && e.ctrlKey) {
      e.preventDefault();
      setPopupOpen(true);
    }
  };

  return (
    <div className="relative flex-1">
      <div
        className={cn(
          "relative flex items-start rounded-md border bg-surface-1 transition-colors",
          error ? "border-danger-strong" : focused ? "border-accent-strong" : "border-subtle"
        )}
      >
        <SearchOutline className="mt-2.5 ml-2.5 size-4 shrink-0 text-tertiary" />
        <div className="relative min-w-0 flex-1">
          <div
            ref={backdropRef}
            aria-hidden
            className="font-mono pointer-events-none absolute inset-0 overflow-hidden px-2.5 py-2 text-13 leading-5 break-words whitespace-pre-wrap"
          >
            {renderBackdrop()}
            {error?.position !== undefined && error.position >= value.length && (
              <span className="decoration-danger-primary inline-block w-1.5 rounded-xs bg-danger-subtle underline decoration-wavy">
                &nbsp;
              </span>
            )}
          </div>
          <textarea
            ref={textareaRef}
            aria-label="JQL query"
            rows={1}
            spellCheck={false}
            autoCapitalize="off"
            autoComplete="off"
            value={value}
            onFocus={() => {
              setFocused(true);
              setPopupOpen(true);
              setCursor(textareaRef.current?.selectionStart ?? value.length);
            }}
            onBlur={() => {
              setFocused(false);
              setTimeout(() => setPopupOpen(false), 150);
            }}
            onScroll={syncScroll}
            onClick={(e) => {
              setCursor(e.currentTarget.selectionStart ?? value.length);
              setPopupOpen(true);
            }}
            onKeyUp={(e) => {
              if (!["ArrowDown", "ArrowUp", "Escape", "Enter", "Tab"].includes(e.key)) {
                setCursor(e.currentTarget.selectionStart ?? value.length);
              }
            }}
            onChange={(e) => {
              onChange(e.target.value);
              setCursor(e.target.selectionStart ?? e.target.value.length);
              setPopupOpen(true);
            }}
            onKeyDown={handleKeyDown}
            className="font-mono caret-primary relative z-10 block min-h-[36px] w-full resize-none bg-transparent px-2.5 py-2 text-13 leading-5 text-transparent outline-none selection:bg-accent-subtle"
          />
        </div>
        <button
          type="button"
          onClick={() => {
            setPopupOpen(false);
            onSubmit(value);
          }}
          disabled={isLoading}
          className="m-1 inline-flex h-7 shrink-0 items-center rounded bg-accent-primary px-3 text-12 font-medium text-on-color hover:opacity-90 disabled:opacity-60"
        >
          {isLoading ? "Searching…" : "Search"}
        </button>
      </div>

      {popupOpen && suggestions.length > 0 && (
        <div className="shadow-lg absolute top-full left-0 z-30 mt-1 max-h-64 w-full max-w-lg overflow-y-auto rounded-md border border-subtle bg-surface-1 py-1">
          {suggestions.map((s, idx) => (
            <button
              // oxlint-disable-next-line react/no-array-index-key -- suggestions can repeat a badge and label; index disambiguates
              key={`${s.badge}-${s.label}-${idx}`}
              type="button"
              onMouseDown={(e) => {
                e.preventDefault();
                applySuggestion(s);
              }}
              className={cn(
                "flex w-full items-center justify-between gap-3 px-3 py-1.5 text-left text-12",
                idx === selectedIdx ? "bg-accent-subtle text-primary" : "text-secondary hover:bg-layer-1"
              )}
            >
              <span className="flex min-w-0 items-center gap-2">
                <span className="font-mono truncate text-12 font-medium text-primary">{s.label}</span>
                {s.description && <span className="truncate text-11 text-tertiary">{s.description}</span>}
              </span>
              <span className="shrink-0 rounded bg-layer-2 px-1.5 py-0.5 text-10 font-medium text-tertiary uppercase">
                {s.badge}
              </span>
            </button>
          ))}
          <div className="border-t border-subtle px-3 py-1 text-10 text-tertiary">
            Tab or Enter to insert · Esc to dismiss · Shift+Enter for new line
          </div>
        </div>
      )}

      {error && (
        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-12 text-danger-primary" role="alert">
          <span>{error.detail}</span>
          {error.position !== undefined && value.length > 0 && (
            <ErrorPositionSnippet query={value} position={error.position} />
          )}
        </div>
      )}
    </div>
  );
}

function ErrorPositionSnippet({ query, position }: { query: string; position: number }) {
  const pos = Math.max(0, Math.min(position, query.length));
  const start = Math.max(0, pos - 16);
  const end = Math.min(query.length, pos + 16);
  const prefix = (start > 0 ? "…" : "") + query.slice(start, pos);
  const bad = pos < query.length ? query[pos] : " ";
  const suffix = query.slice(pos + 1, end) + (end < query.length ? "…" : "");

  return (
    <code className="font-mono rounded bg-danger-subtle px-1.5 py-0.5 text-11 text-secondary">
      <span>{prefix}</span>
      <span className="rounded-xs bg-danger-primary px-0.5 font-bold text-on-color">{bad}</span>
      <span>{suffix}</span>
    </code>
  );
}
