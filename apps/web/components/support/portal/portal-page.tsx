/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { supportService } from "@/services/support.service";
import type { TPortalComment } from "@/services/support.service";
import { EmptyState, Field, SelectInput, TextArea, TextInput, errorText, timeAgo } from "../ui";

type Tab = "boards" | "tickets" | "new" | "help";

const toHtml = (text: string) =>
  text
    .split(/\n{2,}/)
    .filter((p) => p.trim())
    .map((p) => `<p>${p.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/\n/g, "<br>")}</p>`)
    .join("");

function Article({ contact, id, onClose }: { contact: string; id: string; onClose: () => void }) {
  const { data } = useSWR(["portal-article", contact, id], () => supportService.portalArticle(contact, id));
  return (
    <div className="rounded-md border border-subtle p-4">
      <button type="button" className="mb-2 text-12 text-tertiary hover:text-primary" onClick={onClose}>
        Close article
      </button>
      {!data ? (
        <p className="text-13 text-tertiary">Loading…</p>
      ) : (
        <>
          <h2 className="mb-2 text-16 font-semibold text-primary">{data.title}</h2>
          {/* body is sanitised by the server */}
          <div
            className="text-13 text-primary [&_a]:text-accent-primary [&_li]:ml-4 [&_ul]:list-disc"
            dangerouslySetInnerHTML={{ __html: data.body_html ?? "" }}
          />
        </>
      )}
    </div>
  );
}

function Thread({
  comments,
  onReply,
}: {
  comments: TPortalComment[];
  onReply: (parent: string | null, text: string) => Promise<void>;
}) {
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const [text, setText] = useState("");
  const tops = comments.filter((c) => !c.parent);
  const send = async (parent: string | null) => {
    await onReply(parent, text);
    setText("");
    setReplyTo(null);
  };
  const box = (parent: string | null) => (
    <div className="mt-2 flex flex-col gap-2">
      <TextArea
        className="min-h-16"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Write a reply"
      />
      <div className="flex gap-2">
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          label="Send"
          disabled={!text.trim()}
          onClick={() => void send(parent)}
        />
        {parent && (
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={() => setReplyTo(null)} />
        )}
      </div>
    </div>
  );
  const row = (c: TPortalComment) => (
    <div key={c.id} className="py-2">
      <p className="text-12 text-tertiary">
        <span className="font-medium text-primary">{c.author_name}</span>
        {c.from_team ? " (support)" : ""} · {timeAgo(c.created_at)}
      </p>
      <div className="text-13 text-primary" dangerouslySetInnerHTML={{ __html: c.body_html }} />
      {!c.parent && (
        <button
          type="button"
          className="mt-1 text-12 text-tertiary hover:text-primary"
          onClick={() => {
            setReplyTo(c.id);
            setText("");
          }}
        >
          Reply
        </button>
      )}
    </div>
  );
  return (
    <div>
      {tops.map((c) => (
        <div key={c.id} className="border-b border-subtle last:border-0">
          {row(c)}
          <div className="ml-5 border-l border-subtle pl-3">{comments.filter((r) => r.parent === c.id).map(row)}</div>
          {replyTo === c.id && <div className="ml-5 pb-2 pl-3">{box(c.id)}</div>}
        </div>
      ))}
      <div className="mt-3">
        <p className="text-12 font-medium text-secondary">New message</p>
        {replyTo === null && box(null)}
        {replyTo !== null && <p className="text-12 text-tertiary">Finish your reply above first.</p>}
      </div>
    </div>
  );
}

function TicketView({ contact, id, onBack }: { contact: string; id: string; onBack: () => void }) {
  const { data, mutate } = useSWR(["portal-ticket", contact, id], () => supportService.portalTicket(contact, id));
  if (!data) return <p className="text-13 text-tertiary">Loading…</p>;
  return (
    <div className="flex flex-col gap-3">
      <button type="button" className="self-start text-12 text-tertiary hover:text-primary" onClick={onBack}>
        Back
      </button>
      <h2 className="text-16 font-semibold text-primary">
        <span className="font-mono mr-2 text-13 text-tertiary">{data.key}</span>
        {data.title}
      </h2>
      <p className="text-12 text-tertiary">{data.status}</p>
      <Thread
        comments={data.comments}
        onReply={async (parent, text) => {
          try {
            await supportService.portalReply(contact, id, toHtml(text), parent);
            await mutate();
          } catch (err) {
            setToast({ type: "error", title: "Could not send", message: errorText(err) });
          }
        }}
      />
    </div>
  );
}

function NewTicket({
  contact,
  onCreated,
  onArticle,
}: {
  contact: string;
  onCreated: (id: string) => void;
  onArticle: (id: string) => void;
}) {
  const { data: desks } = useSWR(["portal-desks", contact], () => supportService.portalDesks(contact));
  const [desk, setDesk] = useState("");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [hints, setHints] = useState<{ id: string; title: string; excerpt: string }[]>([]);
  useEffect(() => {
    const q = `${title} ${body}`.trim();
    if (q.length < 4) {
      setHints([]);
      return;
    }
    const t = setTimeout(() => {
      supportService
        .portalSuggest(contact, q, desk || undefined)
        .then(setHints)
        .catch(() => setHints([]));
    }, 350);
    return () => clearTimeout(t);
  }, [title, body, desk, contact]);
  const submit = async () => {
    try {
      const t = await supportService.portalCreateTicket(contact, {
        desk: desk || desks?.[0]?.id || "",
        title,
        description_html: toHtml(body),
      });
      onCreated(t.id);
    } catch (err) {
      setToast({ type: "error", title: "Could not send your request", message: errorText(err) });
    }
  };
  return (
    <div className="flex max-w-2xl flex-col gap-3">
      {desks && desks.length > 1 && (
        <Field label="Service">
          <SelectInput value={desk} onChange={(e) => setDesk(e.target.value)}>
            {desks.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </SelectInput>
        </Field>
      )}
      <Field label="What do you need help with?">
        <TextInput value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Short summary" />
      </Field>
      {hints.length > 0 && (
        <div className="rounded-md bg-layer-1 px-3 py-2">
          <p className="mb-1 text-12 font-medium text-secondary">These articles might answer it</p>
          <ul>
            {hints.map((h) => (
              <li key={h.id} className="py-0.5">
                <button
                  type="button"
                  className="text-13 text-accent-primary hover:underline"
                  onClick={() => onArticle(h.id)}
                >
                  {h.title}
                </button>
                <span className="ml-2 text-12 text-tertiary">{h.excerpt.slice(0, 90)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <Field label="Details">
        <TextArea className="min-h-32" value={body} onChange={(e) => setBody(e.target.value)} />
      </Field>
      <div>
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          label="Send request"
          disabled={!title.trim()}
          onClick={() => void submit()}
        />
      </div>
    </div>
  );
}

function Portal({ contact }: { contact: string }) {
  const [tab, setTab] = useState<Tab>("boards");
  const [ticket, setTicket] = useState<string | null>(null);
  const [article, setArticle] = useState<string | null>(() =>
    typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("article")
  );
  const [q, setQ] = useState("");
  const { data: boards } = useSWR(["portal-boards", contact], () => supportService.portalBoards(contact));
  const { data: tickets, mutate } = useSWR(["portal-tickets", contact], () => supportService.portalTickets(contact));
  const { data: kb } = useSWR(tab === "help" ? ["portal-kb", contact, q] : null, () =>
    supportService.portalArticles(contact, q || undefined)
  );
  const go = (t: Tab) => {
    setTab(t);
    setTicket(null);
    setArticle(null);
  };
  const tabs: [Tab, string][] = [
    ["boards", "Boards"],
    ["tickets", "My requests"],
    ["new", "New request"],
    ["help", "Help articles"],
  ];
  return (
    <div className="flex flex-col gap-4">
      <nav className="flex gap-1 border-b border-subtle">
        {tabs.map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => go(k)}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-13 font-medium",
              tab === k ? "border-accent-strong text-primary" : "border-transparent text-tertiary hover:text-primary"
            )}
          >
            {label}
          </button>
        ))}
      </nav>
      {article && <Article contact={contact} id={article} onClose={() => setArticle(null)} />}
      {ticket && <TicketView contact={contact} id={ticket} onBack={() => setTicket(null)} />}
      {!ticket && tab === "boards" && (
        <>
          {boards?.length === 0 && (
            <EmptyState
              title="No boards yet"
              body="Your organisation has no boards. Use New request to contact support."
            />
          )}
          {boards?.map((b) => (
            <section key={b.id}>
              <h2 className="text-14 font-semibold text-primary">
                {b.name}{" "}
                <span className="font-normal text-tertiary">
                  {b.open_count} open of {b.total_count}
                </span>
              </h2>
              <ul className="divide-y divide-subtle">
                {b.tickets.map((t) => (
                  <li key={t.id}>
                    <button
                      type="button"
                      className="flex w-full items-center gap-3 py-1.5 text-left text-13 hover:bg-layer-transparent-hover"
                      onClick={() => setTicket(t.id)}
                    >
                      <span className="font-mono w-20 text-12 text-tertiary">{t.key}</span>
                      <span className="min-w-0 flex-1 truncate text-primary">{t.title}</span>
                      <span className="w-32 text-secondary">{t.state}</span>
                      <span className="w-20 text-tertiary">{timeAgo(t.updated_at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </>
      )}
      {!ticket && tab === "tickets" && (
        <ul className="divide-y divide-subtle">
          {tickets?.results.map((t) => (
            <li key={t.id}>
              <button
                type="button"
                className="flex w-full items-center gap-3 py-1.5 text-left text-13 hover:bg-layer-transparent-hover"
                onClick={() => setTicket(t.id)}
              >
                <span className="font-mono w-20 text-12 text-tertiary">{t.key}</span>
                <span className="min-w-0 flex-1 truncate text-primary">{t.title}</span>
                <span className="w-32 text-secondary">{t.status}</span>
              </button>
            </li>
          ))}
          {tickets?.results.length === 0 && <li className="py-4 text-13 text-tertiary">No requests yet.</li>}
        </ul>
      )}
      {!ticket && tab === "new" && (
        <NewTicket
          contact={contact}
          onArticle={setArticle}
          onCreated={(id) => {
            void mutate();
            setTab("tickets");
            setTicket(id);
          }}
        />
      )}
      {!ticket && tab === "help" && (
        <div className="flex flex-col gap-2">
          <TextInput
            className="max-w-sm"
            placeholder="Search help articles"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <ul className="divide-y divide-subtle">
            {kb?.results.map((a) => (
              <li key={a.id}>
                <button
                  type="button"
                  className="flex w-full flex-col py-1.5 text-left hover:bg-layer-transparent-hover"
                  onClick={() => setArticle(a.id)}
                >
                  <span className="text-13 font-medium text-primary">{a.title}</span>
                  <span className="text-12 text-tertiary">{a.excerpt.slice(0, 120)}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function PortalPage() {
  const { data: contacts, error } = useSWR("portal-me", () => supportService.portalMe());
  const [picked, setPicked] = useState("");
  const contact = contacts?.find((c) => c.contact_id === picked) ?? contacts?.[0];
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4 p-6">
      <div className="flex items-center gap-3">
        <h1 className="text-18 font-semibold text-primary">
          {contact ? `${contact.workspace_name} support` : "Support"}
        </h1>
        {contacts && contacts.length > 1 && (
          <SelectInput
            className="ml-auto w-64"
            value={contact?.contact_id}
            onChange={(e) => setPicked(e.target.value)}
            aria-label="Organisation"
          >
            {contacts.map((c) => (
              <option key={c.contact_id} value={c.contact_id}>
                {c.workspace_name} {c.organisation ? `· ${c.organisation}` : ""}
              </option>
            ))}
          </SelectInput>
        )}
        {contacts && contacts.length === 1 && contact?.organisation && (
          <span className="ml-auto text-13 text-tertiary">{contact.organisation}</span>
        )}
      </div>
      {error && <EmptyState title="Please sign in" body="Open the invite link you received by email." />}
      {contacts?.length === 0 && (
        <EmptyState title="No support access" body="This account is not linked to a support organisation." />
      )}
      {contact && <Portal key={contact.contact_id} contact={contact.contact_id} />}
    </div>
  );
}
