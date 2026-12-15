/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { cn } from "@plane/utils";
import {
  confirmStatusEmail,
  fetchStatusFeed,
  statusEmailPreferences,
  subscribeToStatus,
} from "@/services/status-page.service";
import type { TStatusFeed, TStatusIncident, TStatusLevel } from "@/services/status-page.service";

const LEVEL: Record<TStatusLevel, { label: string; dot: string; bar: string }> = {
  operational: { label: "All systems operational", dot: "bg-success-primary", bar: "bg-success-primary" },
  degraded: { label: "Degraded performance", dot: "bg-warning-primary", bar: "bg-warning-primary" },
  outage: { label: "Service outage", dot: "bg-danger-primary", bar: "bg-danger-primary" },
};

const when = (value: string) =>
  new Date(value).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

function Incident({ incident }: { incident: TStatusIncident }) {
  return (
    <li className="py-4">
      <div className="flex items-baseline justify-between gap-4">
        <h3 className="text-15 font-medium text-primary">{incident.title}</h3>
        <span className="shrink-0 text-12 text-tertiary">
          {incident.is_resolved ? "Resolved" : incident.impact === "outage" ? "Outage" : "Degraded"}
        </span>
      </div>
      {incident.components && incident.components.length > 0 && (
        <p className="text-12 text-secondary">Affects {incident.components.join(", ")}</p>
      )}
      <p className="text-12 text-tertiary">
        Started {when(incident.started_at)}
        {incident.resolved_at ? ` · resolved ${when(incident.resolved_at)}` : ""}
      </p>
      {incident.updates.length > 0 && (
        <ul className="mt-2 flex flex-col gap-2 border-l border-subtle pl-3">
          {incident.updates.map((u, i) => (
            // oxlint-disable-next-line react/no-array-index-key -- incident updates have no id; the list is static per render
            <li key={i} className="text-13 text-secondary">
              <span className="block text-11 text-tertiary">{when(u.created_at)}</span>
              <span className="whitespace-pre-wrap">{u.body}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** Signed-out, read-only status page. Shows the same "not found" for an unknown workspace and a switched-off page. */
export function PublicStatusPage({ slug }: { slug: string }) {
  const [feed, setFeed] = useState<TStatusFeed | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetchStatusFeed(slug)
      .then(setFeed)
      .catch(() => setFailed(true));
  }, [slug]);

  if (failed)
    return <Shell title="Status unavailable">The status page could not be loaded. Try again in a minute.</Shell>;
  if (feed === undefined) return <Shell title="Loading status…" />;
  if (feed === null)
    return (
      <Shell title="No status page here">This address has no public status page. Check the link you were given.</Shell>
    );
  const level = LEVEL[feed.status];
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-6 py-12">
      <header>
        <p className="text-13 text-tertiary">{feed.title}</p>
        <div className="mt-2 flex items-center gap-3">
          <span className={cn("size-3 rounded-full", level.dot)} />
          <h1 className="text-20 font-semibold text-primary">{level.label}</h1>
        </div>
      </header>
      {feed.components && feed.components.length > 0 && (
        <section aria-label="Components">
          <ul className="divide-y divide-subtle">
            {feed.components.map((c) => (
              <li key={c.id} className="flex items-center justify-between py-2 text-14">
                <span className="text-primary">{c.name}</span>
                <span className="flex items-center gap-2 text-13 text-secondary">
                  <span className={cn("size-2 rounded-full", LEVEL[c.status].dot)} />
                  {c.status === "operational" ? "Operational" : c.status === "outage" ? "Outage" : "Degraded"}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-label="Current incidents">
        <h2 className="text-13 font-medium text-tertiary">Current incidents</h2>
        {feed.incidents.length === 0 ? (
          <p className="py-4 text-13 text-secondary">No incidents right now.</p>
        ) : (
          <ul className="divide-y divide-subtle">
            {feed.incidents.map((i) => (
              <Incident key={i.id} incident={i} />
            ))}
          </ul>
        )}
      </section>
      <section aria-label="Last 90 days">
        <h2 className="text-13 font-medium text-tertiary">Last 90 days</h2>
        <div className="mt-2 flex h-8 items-stretch gap-px" role="img" aria-label="Daily status for the last 90 days">
          {feed.days.map((d) => (
            <span
              key={d.date}
              title={`${d.date}: ${LEVEL[d.status].label}`}
              className={cn(
                "flex-1 rounded-[1px]",
                d.status === "operational" ? "bg-success-primary/70" : LEVEL[d.status].bar
              )}
            />
          ))}
        </div>
        {feed.history.length > 0 && (
          <ul className="mt-4 divide-y divide-subtle">
            {feed.history.map((i) => (
              <Incident key={i.id} incident={i} />
            ))}
          </ul>
        )}
      </section>
      <Subscribe slug={slug} components={feed.components ?? []} />
    </div>
  );
}

function Subscribe({ slug, components }: { slug: string; components: { id: string; name: string }[] }) {
  const [email, setEmail] = useState("");
  // none ticked = every component
  const [picked, setPicked] = useState<string[]>([]);
  // opened from a status email (confirm / preferences): the email's own action is shown instead of the form
  const fromMail = typeof window !== "undefined" && /[?&](confirm|unsubscribe)=/.test(window.location.search);
  const [state, setState] = useState<"idle" | "busy" | "sent" | "invalid" | "failed">("idle");
  return (
    <section aria-label="Subscribe to updates" className="border-t border-subtle pt-6">
      <h2 className="text-13 font-medium text-tertiary">Get updates by email</h2>
      <EmailLinkAction slug={slug} components={components} />
      {fromMail ? null : state === "sent" ? (
        <p className="py-2 text-13 text-secondary">Check your inbox: we sent a link to confirm your address.</p>
      ) : (
        <form
          className="mt-2 flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setState("busy");
            subscribeToStatus(slug, email, picked)
              .then(setState)
              .catch(() => setState("failed"));
          }}
        >
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            aria-label="Email address"
            placeholder="you@company.com"
            className="h-8 w-64 rounded-md border border-subtle bg-transparent px-2 text-13 text-primary"
          />
          <button
            type="submit"
            disabled={state === "busy"}
            className="h-8 rounded-md bg-accent-primary px-3 text-13 font-medium text-on-color disabled:opacity-60"
          >
            Subscribe
          </button>
        </form>
      )}
      {!fromMail && state !== "sent" && components.length > 1 && (
        <fieldset className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-12 text-secondary">
          <legend className="sr-only">Components</legend>
          <span className="text-tertiary">{picked.length === 0 ? "All components, or only:" : "Only:"}</span>
          {components.map((c) => (
            <label key={c.id} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={picked.includes(c.id)}
                onChange={(e) =>
                  setPicked((cur) => (e.target.checked ? [...cur, c.id] : cur.filter((x) => x !== c.id)))
                }
              />
              {c.name}
            </label>
          ))}
        </fieldset>
      )}
      {state === "invalid" && <p className="pt-1 text-12 text-danger-primary">Enter a valid email address.</p>}
      {state === "failed" && <p className="pt-1 text-12 text-danger-primary">Could not subscribe. Try again later.</p>}
    </section>
  );
}

/** From a status mail: pick which components to hear about, or stop the emails. */
function ComponentPreferences(props: { slug: string; token: string; components: { id: string; name: string }[] }) {
  const { slug, token, components } = props;
  const [picked, setPicked] = useState<string[] | null>(null);
  const [state, setState] = useState<"loading" | "idle" | "saved" | "gone" | "unsubscribed" | "failed">("loading");
  useEffect(() => {
    statusEmailPreferences(slug, token)
      .then((ids) => {
        setPicked(ids ?? []);
        setState(ids ? "idle" : "gone");
        return undefined;
      })
      .catch(() => setState("failed"));
  }, [slug, token]);
  if (state === "loading") return null;
  if (state === "gone") return <p className="py-2 text-13 text-secondary">This link is no longer valid.</p>;
  if (state === "unsubscribed") return <p className="py-2 text-13 text-secondary">You are unsubscribed.</p>;
  return (
    <div className="flex flex-col gap-2 py-2 text-13 text-secondary">
      <span>Which parts do you want emails about? None ticked means all of them.</span>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-12">
        {components.map((c) => (
          <label key={c.id} className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={(picked ?? []).includes(c.id)}
              onChange={(e) =>
                setPicked((cur) => (e.target.checked ? [...(cur ?? []), c.id] : (cur ?? []).filter((x) => x !== c.id)))
              }
            />
            {c.name}
          </label>
        ))}
      </div>
      <div className="flex items-center gap-3">
        <button
          type="button"
          className="h-8 rounded-md bg-accent-primary px-3 text-13 font-medium text-on-color"
          onClick={() =>
            statusEmailPreferences(slug, token, picked ?? [])
              .then((ids) => setState(ids ? "saved" : "failed"))
              .catch(() => setState("failed"))
          }
        >
          Save
        </button>
        <button
          type="button"
          className="text-13 text-tertiary hover:text-primary hover:underline"
          onClick={() =>
            confirmStatusEmail(slug, "unsubscribe", token)
              .then((ok) => setState(ok ? "unsubscribed" : "failed"))
              .catch(() => setState("failed"))
          }
        >
          Unsubscribe from all
        </button>
        {state === "saved" && <span className="text-12 text-secondary">Saved.</span>}
        {state === "failed" && <span className="text-12 text-danger-primary">Could not save. Try again.</span>}
      </div>
    </div>
  );
}

/** The link in a status email lands here; nothing changes until the visitor clicks (mail scanners open links). */
function EmailLinkAction({ slug, components }: { slug: string; components: { id: string; name: string }[] }) {
  const params = typeof window === "undefined" ? null : new URLSearchParams(window.location.search);
  const action = params?.get("confirm") ? "confirm" : params?.get("unsubscribe") ? "unsubscribe" : null;
  const token = action ? (params?.get(action) ?? "") : "";
  const [state, setState] = useState<"idle" | "busy" | "done" | "failed">("idle");
  if (!action) return null;
  if (action === "unsubscribe" && state === "idle" && components.length > 1)
    return <ComponentPreferences slug={slug} token={token} components={components} />;
  if (state === "done")
    return (
      <p className="py-2 text-13 text-secondary">
        {action === "confirm" ? "You are subscribed." : "You are unsubscribed."}
      </p>
    );
  return (
    <div className="flex items-center gap-3 py-2">
      <span className="text-13 text-secondary">
        {action === "confirm" ? "Confirm that you want status emails." : "Stop status emails to this address?"}
      </span>
      <button
        type="button"
        disabled={state === "busy"}
        className="h-8 rounded-md bg-accent-primary px-3 text-13 font-medium text-on-color disabled:opacity-60"
        onClick={() => {
          setState("busy");
          confirmStatusEmail(slug, action, token)
            .then((ok) => setState(ok ? "done" : "failed"))
            .catch(() => setState("failed"));
        }}
      >
        {action === "confirm" ? "Confirm subscription" : "Unsubscribe"}
      </button>
      {state === "failed" && <span className="text-12 text-danger-primary">This link is no longer valid.</span>}
    </div>
  );
}

function Shell({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="flex min-h-screen w-full items-center justify-center bg-canvas px-6">
      <div className="flex w-full max-w-md flex-col items-center gap-2 rounded-xl border border-subtle bg-surface-1 px-8 py-10 text-center">
        <h1 className="text-16 font-semibold text-primary">{title}</h1>
        {children && <p className="text-13 text-secondary">{children}</p>}
      </div>
    </div>
  );
}
