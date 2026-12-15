/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { cn } from "@plane/utils";
import { supportService } from "@/services/support.service";

type Props = {
  workspaceSlug: string;
  isPublic: boolean;
  onTogglePublic: (isPublic: boolean) => void;
  onInsertTemplate: (html: string) => void;
};

/** Sits above the comment box on support tickets: internal note vs public reply, plus reply templates. */
export function SupportReplyBar({ workspaceSlug, isPublic, onTogglePublic, onInsertTemplate }: Props) {
  const { data: templates } = useSWR(
    ["support-canned", workspaceSlug],
    () => supportService.listCanned(workspaceSlug),
    {
      revalidateOnFocus: false,
    }
  );

  const { data: articles } = useSWR(
    ["support-kb-published", workspaceSlug],
    () => supportService.kbArticles(workspaceSlug, { status: "published" }),
    { revalidateOnFocus: false }
  );

  return (
    <div
      className={cn(
        "mb-1.5 flex items-center gap-2 rounded-md border px-2 py-1.5 text-12",
        isPublic ? "border-accent-strong bg-accent-subtle" : "border-subtle bg-layer-1"
      )}
    >
      <div
        className="flex rounded-md border border-subtle bg-surface-1 p-0.5"
        role="radiogroup"
        aria-label="Reply type"
      >
        {[
          { value: false, label: "Internal note" },
          { value: true, label: "Reply to customer" },
        ].map((opt) => (
          <button
            key={opt.label}
            type="button"
            role="radio"
            aria-checked={isPublic === opt.value}
            onClick={() => onTogglePublic(opt.value)}
            className={cn(
              "rounded px-2 py-0.5 font-medium",
              isPublic === opt.value
                ? opt.value
                  ? "bg-accent-primary text-on-color"
                  : "bg-layer-2 text-primary"
                : "text-tertiary hover:text-primary"
            )}
          >
            {opt.label}
          </button>
        ))}
      </div>
      <span className={cn("flex-1 truncate", isPublic ? "text-accent-primary" : "text-tertiary")}>
        {isPublic ? "Visible in the client portal and emailed to the reporter." : "Only your team sees this."}
      </span>
      {templates && templates.length > 0 && (
        <select
          aria-label="Insert reply template"
          className="h-6 rounded border border-subtle bg-surface-1 px-1.5 text-12 text-secondary"
          value=""
          onChange={(e) => {
            const template = templates.find((t) => t.id === e.target.value);
            if (template) {
              onInsertTemplate(template.body_html);
              onTogglePublic(true);
            }
          }}
        >
          <option value="">Insert template…</option>
          {templates.map((t) => (
            <option key={t.id} value={t.id}>
              {t.shortcut ? `${t.shortcut}  ${t.title}` : t.title}
            </option>
          ))}
        </select>
      )}
      {articles && articles.results.length > 0 && (
        <select
          aria-label="Link a help article"
          className="h-6 max-w-40 rounded border border-subtle bg-surface-1 px-1.5 text-12 text-secondary"
          value=""
          onChange={(e) => {
            const article = articles.results.find((a) => a.id === e.target.value);
            if (article && !article.is_internal) {
              const href = `${window.location.origin}/portal/?article=${article.id}`;
              onInsertTemplate(
                `<p>This article may help: <a href="${href}">${article.title.replace(/</g, "&lt;")}</a></p>`
              );
              onTogglePublic(true);
            }
          }}
        >
          <option value="">Link article…</option>
          {articles.results
            .filter((a) => !a.is_internal)
            .map((a) => (
              <option key={a.id} value={a.id}>
                {a.title}
              </option>
            ))}
        </select>
      )}
    </div>
  );
}
