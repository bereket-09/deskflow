/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { supportService } from "@/services/support.service";
import type { TKbArticle } from "@/services/support.service";
import { Checkbox, EmptyState, Field, SelectInput, TextInput, errorText, timeAgo } from "../ui";
import { SimpleRichText } from "./simple-rich-text";

type Draft = {
  id: string | null;
  title: string;
  body_html: string;
  category: string;
  desk: string;
  status: "draft" | "published";
  is_internal: boolean;
};
const EMPTY: Draft = {
  id: null,
  title: "",
  body_html: "",
  category: "",
  desk: "",
  status: "draft",
  is_internal: false,
};

export function KnowledgePage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [newCat, setNewCat] = useState("");
  const { data: desks } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));
  const { data: cats, mutate: mutateCats } = useSWR(slug ? ["kb-cats", slug] : null, () =>
    supportService.kbCategories(slug)
  );
  const { data, mutate } = useSWR(slug ? ["kb-articles", slug, q, filter] : null, () =>
    supportService.kbArticles(slug, { q: q || undefined, category: filter || undefined })
  );
  const open = async (a: TKbArticle) => {
    const full = await supportService.getKbArticle(slug, a.id);
    setDraft({
      id: full.id,
      title: full.title,
      body_html: full.body_html ?? "",
      category: full.category ?? "",
      desk: full.desk ?? "",
      status: full.status,
      is_internal: full.is_internal,
    });
  };
  const save = async (status?: "draft" | "published") => {
    if (!draft) return;
    const payload = {
      title: draft.title,
      body_html: draft.body_html,
      category: draft.category || null,
      desk: draft.desk || null,
      is_internal: draft.is_internal,
      status: status ?? draft.status,
    } as unknown as Partial<TKbArticle>;
    try {
      const saved = draft.id
        ? await supportService.updateKbArticle(slug, draft.id, payload)
        : await supportService.createKbArticle(slug, payload);
      setDraft({ ...draft, id: saved.id, status: saved.status });
      void mutate();
      setToast({ type: "success", title: saved.status === "published" ? "Published" : "Saved as draft" });
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    }
  };
  const addCategory = async () => {
    try {
      await supportService.createKbCategory(slug, newCat);
      setNewCat("");
      void mutateCats();
    } catch (err) {
      setToast({ type: "error", title: "Could not add the category", message: errorText(err) });
    }
  };
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 p-6">
      <div className="flex items-center gap-3">
        <h1 className="text-18 font-semibold text-primary">Knowledge base</h1>
        <TextInput
          className="ml-4 w-64"
          placeholder="Search articles"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <div className="ml-auto">
          <Button variant="primary" size="md" stretch="auto" label="New article" onClick={() => setDraft(EMPTY)} />
        </div>
      </div>
      <div className="grid grid-cols-[16rem_1fr] gap-6">
        <div className="flex flex-col gap-3">
          <ul>
            <li>
              <button
                type="button"
                onClick={() => setFilter("")}
                className={cn(
                  "w-full rounded px-2 py-1 text-left text-13",
                  !filter ? "bg-layer-2 text-primary" : "text-secondary hover:bg-layer-transparent-hover"
                )}
              >
                All articles
              </button>
            </li>
            {cats?.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => setFilter(c.id)}
                  className={cn(
                    "flex w-full justify-between rounded px-2 py-1 text-left text-13",
                    filter === c.id ? "bg-layer-2 text-primary" : "text-secondary hover:bg-layer-transparent-hover"
                  )}
                >
                  <span className="truncate">{c.name}</span>
                  <span className="text-tertiary">{c.article_count}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="flex gap-1">
            <TextInput
              placeholder="New category"
              value={newCat}
              onChange={(e) => setNewCat(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && newCat.trim() && void addCategory()}
            />
          </div>
          <ul className="divide-y divide-subtle">
            {data?.results.map((a) => (
              <li key={a.id}>
                <button
                  type="button"
                  onClick={() => void open(a)}
                  className={cn(
                    "flex w-full flex-col items-start gap-0.5 px-2 py-1.5 text-left",
                    draft?.id === a.id ? "bg-layer-2" : "hover:bg-layer-transparent-hover"
                  )}
                >
                  <span className="w-full truncate text-13 font-medium text-primary">{a.title}</span>
                  <span className="text-12 text-tertiary">
                    {a.status === "draft" ? "Draft" : "Published"}
                    {a.is_internal ? " · Internal" : ""} · {timeAgo(a.updated_at)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        {!draft && (
          <EmptyState
            title="Pick an article or write a new one"
            body="Published articles are suggested to customers while they write a ticket, and you can link them in replies."
          />
        )}
        {draft && (
          <div className="flex flex-col gap-3">
            <Field label="Title">
              <TextInput value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Category">
                <SelectInput value={draft.category} onChange={(e) => setDraft({ ...draft, category: e.target.value })}>
                  <option value="">None</option>
                  {cats?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </SelectInput>
              </Field>
              <Field label="Desk">
                <SelectInput value={draft.desk} onChange={(e) => setDraft({ ...draft, desk: e.target.value })}>
                  <option value="">All desks</option>
                  {desks?.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.display_name || d.project_name}
                    </option>
                  ))}
                </SelectInput>
              </Field>
            </div>
            <SimpleRichText
              value={draft.body_html}
              onChange={(html) => setDraft((d) => (d ? { ...d, body_html: html } : d))}
            />
            <Checkbox
              checked={draft.is_internal}
              label="Internal only"
              hint="Agents can read it; customers never see it."
              onChange={(v) => setDraft({ ...draft, is_internal: v })}
            />
            <div className="flex items-center gap-2">
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                label={draft.status === "published" ? "Save" : "Publish"}
                disabled={!draft.title.trim()}
                onClick={() => void save("published")}
              />
              {draft.status === "published" ? (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label="Unpublish"
                  onClick={() => void save("draft")}
                />
              ) : (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label="Save draft"
                  disabled={!draft.title.trim()}
                  onClick={() => void save("draft")}
                />
              )}
              {draft.id && (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label="Delete"
                  onClick={() => {
                    if (!window.confirm("Delete this article?")) return;
                    void supportService.deleteKbArticle(slug, draft.id as string).then(() => {
                      setDraft(null);
                      void mutate();
                      return undefined;
                    });
                  }}
                />
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
