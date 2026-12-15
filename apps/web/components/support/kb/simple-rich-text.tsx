/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef } from "react";

const TOOLS: { label: string; cmd: string; arg?: string }[] = [
  { label: "B", cmd: "bold" },
  { label: "I", cmd: "italic" },
  { label: "H2", cmd: "formatBlock", arg: "h2" },
  { label: "H3", cmd: "formatBlock", arg: "h3" },
  { label: "List", cmd: "insertUnorderedList" },
  { label: "1.", cmd: "insertOrderedList" },
];

/** A small rich-text box for help articles: bold, italic, headings, lists and links. Content is sanitised on the server. */
export function SimpleRichText({ value, onChange }: { value: string; onChange: (html: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (ref.current && ref.current.innerHTML !== value) ref.current.innerHTML = value;
  }, [value]);
  const exec = (cmd: string, arg?: string) => {
    ref.current?.focus();
    document.execCommand(cmd, false, arg);
    onChange(ref.current?.innerHTML ?? "");
  };
  return (
    <div className="rounded-md border border-subtle bg-surface-1">
      <div className="flex gap-1 border-b border-subtle px-2 py-1">
        {TOOLS.map((t) => (
          <button
            key={t.label}
            type="button"
            className="rounded px-2 py-0.5 text-12 font-medium text-secondary hover:bg-layer-transparent-hover"
            onMouseDown={(e) => {
              e.preventDefault();
              exec(t.cmd, t.arg);
            }}
          >
            {t.label}
          </button>
        ))}
        <button
          type="button"
          className="rounded px-2 py-0.5 text-12 font-medium text-secondary hover:bg-layer-transparent-hover"
          onMouseDown={(e) => {
            e.preventDefault();
            const url = window.prompt("Link address");
            if (url) exec("createLink", url);
          }}
        >
          Link
        </button>
      </div>
      <div
        ref={ref}
        contentEditable
        suppressContentEditableWarning
        role="textbox"
        aria-multiline="true"
        aria-label="Article body"
        className="prose-sm min-h-56 px-3 py-2 text-13 text-primary outline-none [&_a]:text-accent-primary [&_h2]:text-16 [&_h2]:font-semibold [&_h3]:font-semibold [&_ol]:list-decimal [&_ol]:pl-5 [&_ul]:list-disc [&_ul]:pl-5"
        onInput={() => onChange(ref.current?.innerHTML ?? "")}
      />
    </div>
  );
}
