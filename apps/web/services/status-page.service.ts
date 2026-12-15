/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TStatusLevel = "operational" | "degraded" | "outage";

export interface TStatusUpdate {
  body: string;
  created_at: string;
}

export interface TStatusIncident {
  id: string;
  title: string;
  impact: "degraded" | "outage";
  is_resolved: boolean;
  started_at: string;
  resolved_at: string | null;
  components?: string[];
  updates: TStatusUpdate[];
}

export interface TStatusFeed {
  title: string;
  status: TStatusLevel;
  incidents: TStatusIncident[];
  history: TStatusIncident[];
  days: { date: string; status: TStatusLevel }[];
  components?: { id: string; name: string; status: TStatusLevel }[];
}

export interface TStatusSettings {
  is_enabled: boolean;
  title: string;
  url: string;
}

export interface TStatusAdminIncident {
  id: string;
  title: string;
  is_resolved: boolean;
  created_at: string;
  is_public: boolean;
  impact: "degraded" | "outage";
  components: string[];
}

export interface TStatusComponent {
  id: string;
  name: string;
  position: number;
}

/** The public feed needs no session: plain fetch, no cookies, no redirect to sign-in on errors. */
export async function fetchStatusFeed(slug: string): Promise<TStatusFeed | null> {
  const res = await fetch(`${API_BASE_URL}/api/status-page/public/${encodeURIComponent(slug)}/`, {
    credentials: "omit",
  });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error("The status page could not be loaded.");
  return (await res.json()) as TStatusFeed;
}

/** Visitor asks for status emails; always answers the same, a confirmation link is mailed. */
export async function subscribeToStatus(
  slug: string,
  email: string,
  components: string[] = []
): Promise<"sent" | "invalid" | "failed"> {
  const res = await fetch(`${API_BASE_URL}/api/status-page/public/${encodeURIComponent(slug)}/subscribe/`, {
    method: "POST",
    credentials: "omit",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, components }),
  });
  if (res.status === 202) return "sent";
  return res.status === 400 ? "invalid" : "failed";
}

/** A subscriber's component choice, read and changed with the token from their status mail. */
export async function statusEmailPreferences(slug: string, token: string, components?: string[]) {
  const res = await fetch(
    `${API_BASE_URL}/api/status-page/public/${encodeURIComponent(slug)}/preferences/${encodeURIComponent(token)}/`,
    components
      ? {
          method: "PATCH",
          credentials: "omit",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ components }),
        }
      : { credentials: "omit" }
  );
  if (!res.ok) return null;
  return ((await res.json()) as { components: string[] }).components;
}

/** Confirm or cancel status emails from the link in the mail; true when it worked. */
export async function confirmStatusEmail(slug: string, action: "confirm" | "unsubscribe", token: string) {
  const res = await fetch(
    `${API_BASE_URL}/api/status-page/public/${encodeURIComponent(slug)}/${action}/${encodeURIComponent(token)}/`,
    { method: "POST", credentials: "omit" }
  );
  return res.ok;
}

const unwrap = <T>(promise: Promise<{ data: T }>) =>
  promise
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class StatusPageAdminService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string) {
    return `/api/status-page/workspaces/${slug}`;
  }

  getSettings(slug: string) {
    return unwrap<TStatusSettings>(this.get(`${this.base(slug)}/settings/`));
  }

  updateSettings(slug: string, data: Partial<Pick<TStatusSettings, "is_enabled" | "title">>) {
    return unwrap<TStatusSettings>(this.patch(`${this.base(slug)}/settings/`, data));
  }

  listIncidents(slug: string) {
    return unwrap<TStatusAdminIncident[]>(this.get(`${this.base(slug)}/incidents/`));
  }

  updateIncident(
    slug: string,
    id: string,
    data: { is_public?: boolean; impact?: "degraded" | "outage"; components?: string[] }
  ) {
    return unwrap<TStatusAdminIncident>(this.patch(`${this.base(slug)}/incidents/${id}/`, data));
  }

  listComponents(slug: string) {
    return unwrap<TStatusComponent[]>(this.get(`${this.base(slug)}/components/`));
  }

  addComponent(slug: string, name: string) {
    return unwrap<TStatusComponent>(this.post(`${this.base(slug)}/components/`, { name }));
  }

  renameComponent(slug: string, id: string, name: string) {
    return unwrap<TStatusComponent>(this.patch(`${this.base(slug)}/components/${id}/`, { name }));
  }

  removeComponent(slug: string, id: string) {
    return unwrap<unknown>(this.delete(`${this.base(slug)}/components/${id}/`));
  }

  listSubscribers(slug: string) {
    return unwrap<TStatusSubscriber[]>(this.get(`${this.base(slug)}/subscribers/`));
  }

  removeSubscriber(slug: string, id: string) {
    return unwrap<unknown>(this.delete(`${this.base(slug)}/subscribers/${id}/`));
  }
}

export type TStatusSubscriber = {
  id: string;
  email: string;
  state: "pending" | "active" | "unsubscribed";
  /** empty = every component */
  components: string[];
  subscribed_at: string | null;
};

export const statusPageAdminService = new StatusPageAdminService();
