/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TSLATier = "standard" | "premium" | "enterprise";
export type TTicketChannel = "portal" | "email" | "phone" | "chat" | "agent";
export type TSupportQueue = "unassigned" | "mine" | "waiting" | "breach_soon" | "breached" | "open" | "closed" | "all";
export type TEscalationLevel = "l1" | "l2" | "l3" | "engineering";

export type TSLAClock = {
  status: "running" | "paused" | "met" | "breached" | "none";
  target_minutes?: number;
  used_minutes?: number;
  remaining_minutes?: number;
  due_at?: string | null;
  warn?: boolean;
};
export type TTicketSLA = {
  policy: string | null;
  paused: boolean;
  resolved_at: string | null;
  first_response: TSLAClock;
  resolution: TSLAClock;
};

export type TSLACalendar = {
  id: string;
  name: string;
  time_zone: string;
  is_24x7: boolean;
  business_days: number[];
  start_time: string;
  end_time: string;
  holidays: { date: string; name: string }[];
};
export type TSLATargetRow = {
  priority: string;
  tier: string;
  first_response_minutes: number;
  resolution_minutes: number;
};
export type TSLAPolicy = {
  id: string;
  name: string;
  desk: string | null;
  calendar: string;
  is_active: boolean;
  pause_state_ids: string[];
  warn_at_percent: number;
  targets: TSLATargetRow[];
};
export type TEscalation = {
  id: string;
  from_level: TEscalationLevel;
  to_level: TEscalationLevel;
  reason: string;
  escalated_by_name: string | null;
  dev_issue: string | null;
  dev_issue_key: string | null;
  created_at: string;
};
export type TSLAStats = {
  first_response_compliance: number | null;
  resolution_compliance: number | null;
  avg_first_response_minutes: number | null;
  avg_resolution_minutes: number | null;
  reopen_rate: number | null;
  first_response_measured: number;
  resolution_measured: number;
};
export type TDashboard = {
  days: number;
  totals: { created: number; open: number; unassigned: number; breached: number; breach_soon: number };
  sla: TSLAStats;
  volume: { date: string; created: number; resolved: number }[];
  backlog: {
    by_priority: { priority: string; label: string; count: number }[];
    by_state: { state: string; count: number }[];
    by_age: { bucket: string; count: number }[];
  };
  by_agent: (TSLAStats & { user: string; name: string; open: number; handled: number })[];
  by_desk: (TSLAStats & { desk: string; name: string; created: number; open: number })[];
};
export type TMonthlyReport = {
  customer: { id: string; name: string; sla_tier: TSLATier };
  month: string;
  summary: TSLAStats & { tickets: number; resolved: number; breached: number };
  tickets: {
    key: string;
    name: string;
    priority: string;
    status: string;
    created_at: string;
    first_response_minutes: number | null;
    first_response_target: number | null;
    first_response_met: boolean | null;
    resolved_at: string | null;
    resolution_minutes: number | null;
    resolution_target: number | null;
    resolution_met: boolean | null;
    reopened: boolean;
  }[];
};
export type THandoverTicket = {
  id: string;
  key: string;
  name: string;
  priority_label: string;
  state_name: string;
  customer_name: string | null;
  assignees: string[];
  escalation_level: TEscalationLevel;
  first_response_due_at: string | null;
  resolution_due_at: string | null;
  created_at: string;
};
export type THandover = {
  generated_at: string;
  p1_p2_open: THandoverTicket[];
  breached: THandoverTicket[];
  about_to_breach: THandoverTicket[];
  unassigned: THandoverTicket[];
  waiting_over_two_days: THandoverTicket[];
  notes: { id: string; body: string; author: string; created_at: string }[];
};
export type TAgentAvailability = {
  user: string;
  name: string;
  status: "available" | "busy" | "offline";
  skills: string[];
  max_open_tickets: number;
  configured: boolean;
};

export interface TCustomer {
  id: string;
  name: string;
  email_domains: string[];
  sla_tier: TSLATier;
  region?: string | null;
  contract_reference: string;
  notes: string;
  external_id: string | null;
  is_active: boolean;
  open_tickets?: number;
  contact_count?: number;
  created_at: string;
}

export interface TCustomerContact {
  id: string;
  customer: string | null;
  customer_name: string | null;
  email: string;
  name: string;
  phone: string;
  can_view_organisation_tickets: boolean;
  is_active: boolean;
  has_portal_access: boolean;
  pending_invite: string | null;
  last_seen_at: string | null;
  created_at: string;
}

export interface TSupportTicket {
  id: string;
  issue: string;
  key: string;
  name: string;
  priority: string;
  priority_label: string;
  state: string | null;
  state_name: string | null;
  state_group: string | null;
  project: string;
  assignee_ids: string[];
  desk: string;
  customer: string | null;
  customer_name: string | null;
  customer_sla_tier: TSLATier | null;
  reporter: string | null;
  reporter_email: string | null;
  reporter_name: string | null;
  channel: TTicketChannel;
  first_response_at: string | null;
  last_customer_activity_at: string | null;
  last_agent_activity_at: string | null;
  merged_into: string | null;
  merged_into_key: string | null;
  escalation_level: TEscalationLevel;
  sla: TTicketSLA | null;
  created_at: string;
  updated_at: string;
}

export interface TSupportDesk {
  id: string;
  project: string;
  project_name: string;
  project_identifier: string;
  is_enabled: boolean;
  portal_enabled: boolean;
  display_name: string;
  waiting_state: string | null;
  reopen_state: string | null;
  default_priority: string;
  email_address: string | null;
  imap_host: string;
  imap_port: number;
  imap_username: string;
  imap_password?: string;
  has_imap_password: boolean;
  imap_folder: string;
  imap_use_ssl: boolean;
  inbound_webhook_secret: string;
  accept_unknown_senders: boolean;
}

export interface TCannedResponse {
  id: string;
  desk: string | null;
  title: string;
  shortcut: string;
  body_html: string;
}

export interface TInboundEmail {
  id: string;
  message_id: string;
  from_address: string;
  subject: string;
  status: string;
  ticket: string | null;
  error: string;
  created_at: string;
}

export interface TPage<T> {
  results: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface TCustomerDetail extends TCustomer {
  contacts: TCustomerContact[];
  stats: { open: number; total: number; p1_open: number };
  recent_tickets: TSupportTicket[];
  incidents: { id: string; title: string; is_resolved: boolean; created_at: string; ticket_count: number }[];
}

export type TMergeResult = {
  comments: number;
  attachments: number;
  watchers: number;
  contacts: number;
  source: string;
  target: string;
};

export type TTicketHit = {
  id: string;
  key: string;
  name: string;
  customer: string | null;
  customer_name: string | null;
  state_name: string | null;
  state_group: string | null;
};

export type TCustomerImpact = {
  customer_count: number;
  ticket_count: number;
  open_ticket_count: number;
  is_ticket: boolean;
  customers: { id: string; name: string; ticket_count: number; open_ticket_count: number }[];
  tickets: {
    id: string;
    key: string;
    name: string;
    priority: string;
    state_name: string | null;
    state_group: string | null;
    is_open: boolean;
    customer: string | null;
    customer_name: string | null;
    merged: boolean;
  }[];
};

export type TCustomerImpactRow = {
  issue: string;
  key: string;
  name: string;
  project: string;
  state_name: string | null;
  state_group: string | null;
  customer_count: number;
  ticket_count: number;
  open_ticket_count: number;
};

export type TIncident = {
  id: string;
  desk: string;
  title: string;
  is_resolved: boolean;
  ticket_count: number;
  created_at: string;
  tickets?: { id: string; key: string; name: string; customer_name: string | null }[];
  updates?: { id: string; body: string; ticket_count: number; created_at: string; author: string }[];
};
export type TCsatGroup = { name: string; responses: number; average: number | null; satisfied_percent: number | null };
export type TCsat = {
  responses: number;
  average: number | null;
  satisfied_percent: number | null;
  by_agent: TCsatGroup[];
  by_desk: TCsatGroup[];
  by_client: TCsatGroup[];
  recent: {
    ticket: string;
    rating: number;
    comment: string;
    responded_at: string;
    title: string;
    client: string | null;
  }[];
};
export type TRegion = {
  id: string;
  code: string;
  name: string;
  time_zone: string;
  shift_start: string;
  shift_end: string;
  is_open: boolean;
  members: { user: string; name: string; level: string; since: string }[];
  history: { user: string; name: string; level: string; from: string; to: string }[];
  shifts: { id: string; user: string; name: string; starts_at: string; ends_at: string }[];
};
export type TOnShift = {
  configured: boolean;
  regions: {
    code: string;
    name: string;
    open: boolean;
    on_shift: { user: string; name: string }[];
    on_call: { user: string; name: string }[];
  }[];
};
export type TKbCategory = { id: string; name: string; desk: string | null; article_count?: number };
export type TKbArticle = {
  id: string;
  title: string;
  desk: string | null;
  category: string | null;
  category_name: string | null;
  status: "draft" | "published";
  is_internal: boolean;
  excerpt: string;
  author: string;
  published_at: string | null;
  updated_at: string;
  view_count: number;
  body_html?: string;
};
export type TWatcher = { user: string; name: string; avatar: string | null };
export type TCustomerBoard = { id: string; name: string; identifier: string };
export type TPortalContact = {
  contact_id: string;
  name: string;
  email: string;
  workspace_name: string;
  organisation: string | null;
  can_view_organisation_tickets: boolean;
};
export type TPortalBoard = {
  id: string;
  name: string;
  identifier: string;
  open_count: number;
  total_count: number;
  tickets: { id: string; key: string; title: string; state: string; state_group: string; updated_at: string }[];
};
export type TPortalComment = {
  id: string;
  body_html: string;
  parent: string | null;
  author_name: string;
  from_team: boolean;
  created_at: string;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class SupportService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string) {
    return `/api/support/workspaces/${slug}`;
  }

  // customers
  listCustomers(slug: string, params: { search?: string; active?: boolean } = {}) {
    return unwrap<TPage<TCustomer>>(this.get(`${this.base(slug)}/customers/`, { params: { ...params, limit: 200 } }));
  }
  getCustomer(slug: string, id: string) {
    return unwrap<TCustomerDetail>(this.get(`${this.base(slug)}/customers/${id}/`));
  }
  createCustomer(slug: string, data: Partial<TCustomer>) {
    return unwrap<TCustomer>(this.post(`${this.base(slug)}/customers/`, data));
  }
  updateCustomer(slug: string, id: string, data: Partial<TCustomer>) {
    return unwrap<TCustomer>(this.patch(`${this.base(slug)}/customers/${id}/`, data));
  }
  deleteCustomer(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/customers/${id}/`));
  }
  customerTickets(slug: string, id: string, status?: "open" | "closed") {
    return unwrap<TPage<TSupportTicket>>(
      this.get(`${this.base(slug)}/customers/${id}/tickets/`, { params: { status, limit: 200 } })
    );
  }

  // contacts
  listContacts(slug: string, params: { customer?: string; search?: string } = {}) {
    return unwrap<TPage<TCustomerContact>>(
      this.get(`${this.base(slug)}/contacts/`, { params: { ...params, limit: 200 } })
    );
  }
  createContact(slug: string, data: Partial<TCustomerContact> & { send_invite?: boolean }) {
    return unwrap<TCustomerContact>(this.post(`${this.base(slug)}/contacts/`, data));
  }
  updateContact(slug: string, id: string, data: Partial<TCustomerContact>) {
    return unwrap<TCustomerContact>(this.patch(`${this.base(slug)}/contacts/${id}/`, data));
  }
  deleteContact(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/contacts/${id}/`));
  }
  inviteContact(slug: string, id: string) {
    return unwrap<{ invite_link: string; expires_at: string }>(this.post(`${this.base(slug)}/contacts/${id}/invite/`));
  }

  // desks
  listDesks(slug: string) {
    return unwrap<TSupportDesk[]>(this.get(`${this.base(slug)}/desks/`));
  }
  createDesk(slug: string, data: Partial<TSupportDesk>) {
    return unwrap<TSupportDesk>(this.post(`${this.base(slug)}/desks/`, data));
  }
  updateDesk(slug: string, id: string, data: Partial<TSupportDesk>) {
    return unwrap<TSupportDesk>(this.patch(`${this.base(slug)}/desks/${id}/`, data));
  }
  inboundLog(slug: string, deskId: string) {
    return unwrap<TPage<TInboundEmail>>(this.get(`${this.base(slug)}/desks/${deskId}/inbound-log/`));
  }
  queue(slug: string, deskId: string, queue: TSupportQueue, params: { customer?: string; priority?: string } = {}) {
    return unwrap<
      TPage<TSupportTicket> & {
        counts: { unassigned: number; mine: number; waiting: number; breach_soon: number; breached: number };
      }
    >(this.get(`${this.base(slug)}/desks/${deskId}/queues/${queue}/`, { params }));
  }

  // tickets
  createTicket(
    slug: string,
    data: {
      desk: string;
      name: string;
      description_html?: string;
      contact?: string;
      customer?: string;
      priority?: string;
      channel?: TTicketChannel;
    }
  ) {
    return unwrap<TSupportTicket>(this.post(`${this.base(slug)}/tickets/`, data));
  }
  mergeTicket(slug: string, id: string, into: string) {
    return unwrap<TSupportTicket & { merge: TMergeResult }>(
      this.post(`${this.base(slug)}/tickets/${id}/merge/`, { into })
    );
  }
  unmergeTicket(slug: string, id: string) {
    return unwrap<TSupportTicket>(this.post(`${this.base(slug)}/tickets/${id}/unmerge/`, {}));
  }
  searchTickets(slug: string, q: string, exclude?: string) {
    const params = new URLSearchParams({ q });
    if (exclude) params.set("exclude", exclude);
    return unwrap<TTicketHit[]>(this.get(`${this.base(slug)}/tickets/search/?${params.toString()}`));
  }
  issueCustomerImpact(slug: string, issueId: string) {
    return unwrap<TCustomerImpact>(this.get(`${this.base(slug)}/issues/${issueId}/customer-impact/`));
  }
  customerImpactList(
    slug: string,
    params: { project?: string; min_customers?: number; min_tickets?: number; order?: string } = {}
  ) {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => v !== undefined && q.set(k, String(v)));
    return unwrap<TPage<TCustomerImpactRow>>(this.get(`${this.base(slug)}/customer-impact/?${q.toString()}`));
  }
  issueTicket(slug: string, issueId: string) {
    return unwrap<{ ticket: TSupportTicket | null }>(this.get(`${this.base(slug)}/issues/${issueId}/ticket/`));
  }
  linkIssue(slug: string, issueId: string, data: { customer?: string | null; contact?: string | null }) {
    return unwrap<{ ticket: TSupportTicket }>(this.patch(`${this.base(slug)}/issues/${issueId}/ticket/`, data));
  }

  // open / total work items per assignee in a project (quick-filter avatar row)
  assigneeCounts(slug: string, projectId: string) {
    return unwrap<Record<string, { open: number; total: number }>>(
      this.get(`${this.base(slug)}/projects/${projectId}/assignee-counts/`)
    );
  }

  // plane data used by the settings screen
  listProjects(slug: string) {
    return unwrap<{ id: string; name: string; identifier: string }[]>(this.get(`/api/workspaces/${slug}/projects/`));
  }
  listStates(slug: string, projectId: string) {
    return unwrap<{ id: string; name: string; group: string }[]>(
      this.get(`/api/workspaces/${slug}/projects/${projectId}/states/`)
    );
  }

  // SLA, escalation
  listCalendars(slug: string) {
    return unwrap<TSLACalendar[]>(this.get(`${this.base(slug)}/sla/calendars/`));
  }
  saveCalendar(slug: string, data: Partial<TSLACalendar>, id?: string) {
    return id
      ? unwrap<TSLACalendar>(this.patch(`${this.base(slug)}/sla/calendars/${id}/`, data))
      : unwrap<TSLACalendar>(this.post(`${this.base(slug)}/sla/calendars/`, data));
  }
  deleteCalendar(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/sla/calendars/${id}/`));
  }
  listPolicies(slug: string) {
    return unwrap<TSLAPolicy[]>(this.get(`${this.base(slug)}/sla/policies/`));
  }
  savePolicy(slug: string, data: Partial<TSLAPolicy>, id?: string) {
    return id
      ? unwrap<TSLAPolicy>(this.patch(`${this.base(slug)}/sla/policies/${id}/`, data))
      : unwrap<TSLAPolicy>(this.post(`${this.base(slug)}/sla/policies/`, data));
  }
  deletePolicy(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/sla/policies/${id}/`));
  }
  createSlaDefaults(slug: string) {
    return unwrap<TSLAPolicy>(this.post(`${this.base(slug)}/sla/defaults/`, {}));
  }
  escalations(slug: string, ticketId: string) {
    return unwrap<{ level: TEscalationLevel; history: TEscalation[] }>(
      this.get(`${this.base(slug)}/tickets/${ticketId}/escalate/`)
    );
  }
  escalate(
    slug: string,
    ticketId: string,
    data: { level: TEscalationLevel; reason?: string; dev_project?: string; dev_issue?: string; dev_name?: string }
  ) {
    return unwrap<{ level: TEscalationLevel; escalation: TEscalation }>(
      this.post(`${this.base(slug)}/tickets/${ticketId}/escalate/`, data)
    );
  }

  // dashboards and reports
  dashboard(slug: string, params: { desk?: string; days?: number }) {
    return unwrap<TDashboard>(this.get(`${this.base(slug)}/support-dashboard/`, { params }));
  }
  monthlyReport(slug: string, params: { customer: string; month: string }) {
    return unwrap<TMonthlyReport>(this.get(`${this.base(slug)}/reports/sla-monthly/`, { params }));
  }
  monthlyReportCsvUrl(slug: string, params: { customer: string; month: string }) {
    const q = new URLSearchParams({ ...params, export: "csv" });
    return `${API_BASE_URL}${this.base(slug)}/reports/sla-monthly/?${q.toString()}`;
  }
  handover(slug: string, deskId: string) {
    return unwrap<THandover>(this.get(`${this.base(slug)}/desks/${deskId}/handover/`));
  }
  addHandoverNote(slug: string, deskId: string, body: string) {
    return unwrap<unknown>(this.post(`${this.base(slug)}/desks/${deskId}/handover/`, { body }));
  }
  availability(slug: string) {
    return unwrap<TAgentAvailability[]>(this.get(`${this.base(slug)}/availability/`));
  }
  setAvailability(slug: string, data: Partial<TAgentAvailability>) {
    return unwrap<TAgentAvailability>(this.patch(`${this.base(slug)}/availability/`, data));
  }
  setAutoAssign(slug: string, deskId: string, is_enabled: boolean) {
    return unwrap<{ is_enabled: boolean }>(
      this.patch(`${this.base(slug)}/desks/${deskId}/auto-assign/`, { is_enabled })
    );
  }
  getAutoAssign(slug: string, deskId: string) {
    return unwrap<{ is_enabled: boolean }>(this.get(`${this.base(slug)}/desks/${deskId}/auto-assign/`));
  }

  // incidents, CSAT
  listIncidents(slug: string, desk?: string) {
    return unwrap<TIncident[]>(this.get(`${this.base(slug)}/incidents/`, { params: { desk } }));
  }
  getIncident(slug: string, id: string) {
    return unwrap<TIncident>(this.get(`${this.base(slug)}/incidents/${id}/`));
  }
  createIncident(slug: string, data: { desk: string; title: string; tickets: string[] }) {
    return unwrap<TIncident>(this.post(`${this.base(slug)}/incidents/`, data));
  }
  updateIncident(
    slug: string,
    id: string,
    data: { title?: string; is_resolved?: boolean; add_tickets?: string[]; remove_tickets?: string[] }
  ) {
    return unwrap<TIncident>(this.patch(`${this.base(slug)}/incidents/${id}/`, data));
  }
  postIncidentUpdate(slug: string, id: string, body: string) {
    return unwrap<{ ticket_count: number }>(this.post(`${this.base(slug)}/incidents/${id}/updates/`, { body }));
  }
  csat(slug: string, params: { desk?: string; days?: number }) {
    return unwrap<TCsat>(this.get(`${this.base(slug)}/csat/`, { params }));
  }

  // regions and on-call
  listRegions(slug: string) {
    return unwrap<TRegion[]>(this.get(`${this.base(slug)}/regions/`));
  }
  createRegion(slug: string, data: Partial<TRegion>) {
    return unwrap<TRegion>(this.post(`${this.base(slug)}/regions/`, data));
  }
  updateRegion(slug: string, id: string, data: Partial<TRegion>) {
    return unwrap<TRegion>(this.patch(`${this.base(slug)}/regions/${id}/`, data));
  }
  deleteRegion(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/regions/${id}/`));
  }
  addRegionMember(slug: string, id: string, user: string, level: string) {
    return unwrap<TRegion>(this.post(`${this.base(slug)}/regions/${id}/members/`, { user, level }));
  }
  removeRegionMember(slug: string, id: string, user: string) {
    return unwrap<TRegion>(this.delete(`${this.base(slug)}/regions/${id}/members/`, undefined, { params: { user } }));
  }
  addOnCall(slug: string, id: string, data: { user: string; starts_at: string; ends_at: string }) {
    return unwrap<TRegion>(this.post(`${this.base(slug)}/regions/${id}/shifts/`, data));
  }
  deleteOnCall(slug: string, shiftId: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/regions/shifts/${shiftId}/`));
  }
  makeRotation(slug: string, id: string, data: { users: string[]; weeks: number; hours?: number; start?: string }) {
    return unwrap<TRegion>(this.post(`${this.base(slug)}/regions/${id}/rotation/`, data));
  }
  onShiftNow(slug: string) {
    return unwrap<TOnShift>(this.get(`${this.base(slug)}/regions/on-shift/`));
  }

  // knowledge base
  kbCategories(slug: string) {
    return unwrap<TKbCategory[]>(this.get(`${this.base(slug)}/kb/categories/`));
  }
  createKbCategory(slug: string, name: string, desk?: string) {
    return unwrap<TKbCategory>(this.post(`${this.base(slug)}/kb/categories/`, { name, desk }));
  }
  deleteKbCategory(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/kb/categories/${id}/`));
  }
  kbArticles(slug: string, params: { q?: string; desk?: string; category?: string; status?: string } = {}) {
    return unwrap<TPage<TKbArticle>>(
      this.get(`${this.base(slug)}/kb/articles/`, { params: { ...params, limit: 200 } })
    );
  }
  getKbArticle(slug: string, id: string) {
    return unwrap<TKbArticle>(this.get(`${this.base(slug)}/kb/articles/${id}/`));
  }
  createKbArticle(slug: string, data: Partial<TKbArticle>) {
    return unwrap<TKbArticle>(this.post(`${this.base(slug)}/kb/articles/`, data));
  }
  updateKbArticle(slug: string, id: string, data: Partial<TKbArticle>) {
    return unwrap<TKbArticle>(this.patch(`${this.base(slug)}/kb/articles/${id}/`, data));
  }
  deleteKbArticle(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/kb/articles/${id}/`));
  }

  // watchers
  watchers(slug: string, issueId: string) {
    return unwrap<TWatcher[]>(this.get(`${this.base(slug)}/issues/${issueId}/watchers/`));
  }
  addWatcher(slug: string, issueId: string, user?: string) {
    return unwrap<TWatcher[]>(this.post(`${this.base(slug)}/issues/${issueId}/watchers/`, user ? { user } : {}));
  }
  removeWatcher(slug: string, issueId: string, user?: string) {
    return unwrap<TWatcher[]>(
      this.delete(`${this.base(slug)}/issues/${issueId}/watchers/`, undefined, { params: user ? { user } : {} })
    );
  }

  // customer boards
  customerBoards(slug: string, customerId: string) {
    return unwrap<TCustomerBoard[]>(this.get(`${this.base(slug)}/customers/${customerId}/boards/`));
  }
  addCustomerBoard(slug: string, customerId: string, project: string) {
    return unwrap<TCustomerBoard[]>(this.post(`${this.base(slug)}/customers/${customerId}/boards/`, { project }));
  }
  removeCustomerBoard(slug: string, customerId: string, project: string) {
    return unwrap<TCustomerBoard[]>(
      this.delete(`${this.base(slug)}/customers/${customerId}/boards/`, undefined, { params: { project } })
    );
  }

  // client portal
  portalMe() {
    return unwrap<TPortalContact[]>(this.get(`/api/support/portal/me/`));
  }
  portalDesks(contact: string) {
    return unwrap<{ id: string; name: string }[]>(this.get(`/api/support/portal/${contact}/desks/`));
  }
  portalBoards(contact: string) {
    return unwrap<TPortalBoard[]>(this.get(`/api/support/portal/${contact}/boards/`));
  }
  portalTickets(contact: string, params: { status?: string; search?: string } = {}) {
    return unwrap<{ results: { id: string; key: string; title: string; status: string }[] }>(
      this.get(`/api/support/portal/${contact}/tickets/`, { params })
    );
  }
  portalTicket(contact: string, id: string) {
    return unwrap<{ id: string; key: string; title: string; status: string; comments: TPortalComment[] }>(
      this.get(`/api/support/portal/${contact}/tickets/${id}/`)
    );
  }
  portalCreateTicket(contact: string, data: { desk: string; title: string; description_html: string }) {
    return unwrap<{ id: string }>(this.post(`/api/support/portal/${contact}/tickets/`, data));
  }
  portalReply(contact: string, ticket: string, body_html: string, parent?: string | null) {
    return unwrap<TPortalComment>(
      this.post(`/api/support/portal/${contact}/tickets/${ticket}/comments/`, { body_html, parent })
    );
  }
  portalSuggest(contact: string, q: string, desk?: string) {
    return unwrap<TKbArticle[]>(this.get(`/api/support/portal/${contact}/kb/suggest/`, { params: { q, desk } }));
  }
  portalArticle(contact: string, id: string) {
    return unwrap<TKbArticle>(this.get(`/api/support/portal/${contact}/kb/${id}/`));
  }
  portalArticles(contact: string, q?: string) {
    return unwrap<TPage<TKbArticle>>(this.get(`/api/support/portal/${contact}/kb/`, { params: { q } }));
  }

  slaForProject(slug: string, project: string) {
    return unwrap<Record<string, TTicketSLA>>(this.get(`${this.base(slug)}/sla/issues/`, { params: { project } }));
  }

  // canned responses
  listCanned(slug: string, desk?: string) {
    return unwrap<TCannedResponse[]>(this.get(`${this.base(slug)}/canned-responses/`, { params: { desk } }));
  }
  createCanned(slug: string, data: Partial<TCannedResponse>) {
    return unwrap<TCannedResponse>(this.post(`${this.base(slug)}/canned-responses/`, data));
  }
  updateCanned(slug: string, id: string, data: Partial<TCannedResponse>) {
    return unwrap<TCannedResponse>(this.patch(`${this.base(slug)}/canned-responses/${id}/`, data));
  }
  deleteCanned(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/canned-responses/${id}/`));
  }
}

export const supportService = new SupportService();
