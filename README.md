# Deskflow: agile delivery and customer support in one self-hosted workspace

![Self-hosted](https://img.shields.io/badge/self--hosted-docker%20compose-2496ED?logo=docker&logoColor=white)
![Django + Python 3.12](https://img.shields.io/badge/API-Django%20%C2%B7%20Python%203.12-092E20?logo=django)
![React Router 7 + Vite](https://img.shields.io/badge/web-React%20Router%207%20%C2%B7%20Vite-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/db-PostgreSQL-4169E1?logo=postgresql&logoColor=white)
[![AGPL-3.0 license](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE.txt)

**Deskflow is a self-hosted replacement for Jira Software and Jira Service Management: sprints, boards and epics for the dev team, and a support desk with SLAs and a customer portal for the clients, on one workspace.**

Customers raise and follow their tickets in a portal that only ever shows their own boards. Engineers work the same tickets on a Jira-style backlog and sprint board. Managers get burndown, velocity, SLA and time-in-status reports without exporting anything. A read-only importer moves a team off Jira, bringing items, comments, work logs, history and people across.

White label built in: name, logo, colours, fonts, layout and the sign-in page are all set from Settings, with up to five saved looks.

> Deskflow is built on the open-source [Plane](https://github.com/makeplane/plane) Community Edition (AGPL-3.0) and adds more than 20 new modules to it. See [Credits and license](#credits-and-license).

![Deskflow: the active sprint board](docs/screenshots/board.png)

> Screenshots use made-up demo data (a "Northwind Labs" workspace with invented people, customers and tickets).

---

## Contents

- [Highlights](#highlights)
- [Screenshots](#screenshots)
- [Features](#features)
- [Coming from Jira](#coming-from-jira)
- [How it fits together](#how-it-fits-together)
- [Quick start (local)](#quick-start-local)
- [Deploy](#deploy)
- [Configuration](#configuration)
- [Tests and checks](#tests-and-checks)
- [Project layout](#project-layout)
- [Roadmap](#roadmap)
- [Credits and license](#credits-and-license)

## Highlights

|                           |                                                                                                                                  |
| ------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| 🏃 **Jira-grade agile**   | Backlog with sprints, start/complete with carry-over, active sprint board with swimlanes and WIP limits, epics with roll-ups     |
| 🎧 **Support desk**       | Queue, customers, portal, SLA policies and calendars, escalation L1 → L3, CSAT, incidents, public status page, knowledge base    |
| 🔒 **Customer isolation** | Each customer is a guest on its own boards only, kept in sync from customer ↔ board links                                        |
| 📊 **Reports**            | Burndown, velocity, sprint report, cumulative flow, time in status, SLA per client, a custom report builder with scheduled email |
| 🔎 **JQL search**         | Jira-style query language, saved filters and a one-click filter bar (people, type, epic, version, component, label)              |
| 🔐 **Enterprise sign-in** | OIDC, SAML 2.0 and LDAP / Active Directory with group → role mapping, audit log, GDPR export and anonymise                       |
| 🎨 **White label**        | Saved looks you switch in one click, and a modern sign-in page in split, centred or minimal layout                               |
| ⚡ **Live**               | Changes from teammates appear without a refresh (server-sent events per project)                                                 |

## Screenshots

| Backlog and sprints                                                                                  | Work item                                                                                                   |
| ---------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| ![Backlog with the open sprint, the next sprint and the backlog](docs/screenshots/backlog.png)       | ![Work item with description, checklist, comments and Jira-style fields](docs/screenshots/work-item.png)    |
| **Support queue with SLA clocks**                                                                    | **Customers and SLA tiers**                                                                                 |
| ![Support queue showing reply and resolve SLA timers per ticket](docs/screenshots/support-queue.png) | ![Customer organisations with domains, SLA tier, contacts and open tickets](docs/screenshots/customers.png) |

<p align="center"><img src="docs/screenshots/branding.png" alt="Branding: live preview of a custom sign-in page" width="540"><br><sub>White label: a saved look with its own name, colour and sign-in page, previewed live.</sub></p>

## Features

**Agile delivery**

- **Backlog and sprints**: open sprints and the backlog on one page; start or complete a sprint and carry unfinished work over; drag items between sprints.
- **Active sprint board**: columns by status, swimlanes (for example by sub-task or assignee), WIP limits, drag to move within the workflow's rules.
- **Epics**: a real work type with an epic picker on items, Σ roll-ups of estimate, time spent and progress, and an Epics page with a draggable timeline.
- **Work types**: Epic, Story, Task, Bug and Sub-task with icons and hierarchy rules; change type at any time.
- **Jira fields**: releases (fix and affects versions), components, resolution, environment, editable reporter, and custom fields you can filter on.
- **Custom workflows**: transition rules per project; status pickers only offer the moves the workflow allows.
- **Automation**: rules modelled on common Jira automations (assign on transition, move parents, notify and more).
- **Time tracking**: estimates, work logs (billable or not), inline edits like Jira, and a timesheet with CSV export.
- **Timesheet approvals**: approvers approve, reject (with a note) or reopen logged time, one entry or a person's whole period at once. Approved time is locked against edits, nobody approves their own, and custom roles can be given the _Approve timesheets_ permission.
- **Planning**: Gantt dependencies with auto-reschedule, critical path, milestones, baselines and deviations; workload and a cross-project timeline; initiatives that group epics and projects.
- **Templates and recurring work**: work item and project templates; recurring items on a schedule.

**Support desk**

- **Queue** with Unassigned, My tickets, Waiting on customer, About to breach and Breached views; public replies and internal notes.
- **Customers** with contacts, tiers, linked boards and ticket history. Contacts are invited to a **customer portal** where they open, follow and reply to their own tickets.
- **SLA** policies by priority and customer tier, business-hour calendars, a clock that pauses while waiting on the customer, and breach warnings in the app, by email and in Slack.
- **Escalation** from L1 to L3 and engineering, with history; **auto-assignment** by skills and agent availability; **shift handover** notes.
- **Major incidents**, a **public status page**, **CSAT** surveys with summaries per agent, desk and client, and a **knowledge base**.

**Search, reports and collaboration**

- **JQL** search with saved filters that also narrow the board and backlog in place.
- **Reports**: burndown (points or count, with scope-change markers), velocity, sprint report, created vs resolved, cumulative flow, time in status, per-client SLA (CSV and print), and a custom report builder.
- **Comments like Jira**: threaded replies, mentions with profile cards, watchers, and an activity feed with All / Comments / History / Work log tabs.
- **Pages with sub-pages**: nest pages inside pages to build a project wiki; each page lists its sub-pages, sub-pages show their parent in the breadcrumb, and the Pages list shows how many each page has.
- **Attachments** open in a viewer (images, PDF, text, video) instead of downloading.
- **Keyboard first**: Jira shortcuts (`c`, `j`/`k`, `g` then `b`/`l`, `?` …) and a command palette (`⌘K`).
- **Teams**: team groupings in the sidebar, and cross-project links limited to boards you can see.
- **Integrations**: Slack channel notifications and due-date reminders; GitHub and GitLab links on work items.

**Platform and security**

- **Single sign-on**: OIDC (PKCE, JWKS, group → role/project mapping), SAML 2.0 and LDAP / Active Directory (with group sync), configured in the admin app.
- **Custom roles** beyond Admin, Member and Guest, including control over who may edit any item.
- **Audit log** with CSV export and retention; **GDPR** export and anonymise.
- **Fast in production**: app files compressed (zstd/gzip) and cached for a year, so a first visit downloads about 2 MB and repeat visits none; 4 API workers by default.
- **Hardening**: security headers, rate limits, a clean `check --deploy` apart from proxy-handled HTTPS, and a backup and point-in-time recovery runbook.
- **White label** in Settings → Branding: product name, logo, favicon, brand colour (primary buttons only or every accent), 11 fonts, corners, density, sidebar style (standard, tinted, dark) and the sign-in page (layout, aurora, grid, colour or picture background, headline, tagline), with a live preview.

## Coming from Jira

| In Jira                                      | In Deskflow                                 |
| -------------------------------------------- | ------------------------------------------- |
| Jira Software boards, backlog, sprints       | Backlog and active sprint board, same flow  |
| Jira Service Management queues, SLAs, portal | Support desk, SLA policies, customer portal |
| JQL and saved filters                        | JQL search and saved filters                |
| Epics, versions, components                  | Epics with roll-ups, releases, components   |
| Automation for Jira                          | Automation rules                            |
| Statuspage                                   | Built-in public status page                 |
| Atlassian Access (SSO)                       | OIDC and SAML built in                      |

**Moving your data**: `tools/jira-import` exports a Jira site **read-only** (items, comments, work logs, watchers, changelogs, sprints, boards and recent attachments), and `manage.py import_jira` and `import_jira_history` bring it into a workspace. Jira people become placeholder accounts until they sign in.

## How it fits together

```mermaid
flowchart LR
  browser([Browser]) --> caddy[Caddy: TLS and routing]
  caddy --> web[web: React Router app]
  caddy --> admin[admin: instance settings]
  caddy --> space[space: public pages]
  caddy --> api[API: Django REST]
  web <-. live updates .-> api
  api --> pg[(PostgreSQL)]
  api --> redis[(Valkey / Redis)]
  api --> mq[[RabbitMQ]]
  mq --> worker[Celery workers and beat]
  worker --> pg
  api --> s3[(MinIO / S3: attachments)]
  live[live: collaborative editing] --> redis
```

The Deskflow modules are Django apps under [`apps/api/plane/`](apps/api/plane): `agile`, `planning`, `workitems`, `workflows`, `automation`, `jql`, `reports`, `customreports`, `timetracking`, `checklists`, `recurring`, `templates`, `initiatives`, `teams`, `support`, `statuspage`, `access`, `roles`, `audit`, `branding`, `slackbridge`, `vcs`, `realtime` and `authentication/sso`. Their screens are in [`apps/web/components/`](apps/web/components), and their routes in [`apps/web/app/routes/extended.ts`](apps/web/app/routes/extended.ts).

## Quick start (local)

You need Docker, Node.js 22.22 or later and pnpm 11.

```bash
git clone https://github.com/bereket-09/deskflow.git && cd deskflow
cp apps/api/.env.example apps/api/.env           # then set SECRET_KEY
docker compose -f docker-compose-local.yml up -d  # Postgres, Redis, RabbitMQ, MinIO, API, workers, Mailpit
pnpm install
pnpm dev                                          # web, admin, space and live
```

| Service                                  | URL                   |
| ---------------------------------------- | --------------------- |
| Web app                                  | http://localhost:3000 |
| Admin (instance settings, SSO, email)    | http://localhost:3001 |
| Public pages (portal links, status page) | http://localhost:3002 |
| API                                      | http://localhost:8000 |
| Mailpit (dev mail catcher)               | http://localhost:8026 |

Open the admin app first to create the instance admin, then create a workspace in the web app. To try the support desk with demo data, run `ALLOW_DEMO_SEED=1 python manage.py seed_support_demo` inside the API container.

## Deploy

The supported production layout is `docker-compose.yml` with Caddy in front. Follow **[`docs/ops/deploy.md`](docs/ops/deploy.md)**; in short:

1. In `apps/api/.env`, set a real `SECRET_KEY`, `DEBUG=0`, `WEB_URL`, `API_BASE_URL`, `CORS_ALLOWED_ORIGINS` (https) and `NUM_PROXIES=1`.
2. Set SMTP in the admin app (Email) and set `EMAIL_FROM`. Never point production at Mailpit.
3. Run `docker compose up -d`. The `migrator` service applies the migrations.
4. Create the instance admin and the workspace, then run `manage.py setup_support_desk --workspace <slug> --project <KEY>` to make a project the support desk.
5. Set up backups with [`docs/ops/backup.md`](docs/ops/backup.md). Security notes are in [`docs/ops/security.md`](docs/ops/security.md), upgrades in [`docs/ops/upgrade.md`](docs/ops/upgrade.md).

On Kubernetes, use the Helm chart in **[`deploy/helm/deskflow`](deploy/helm/deskflow)**: one hostname behind an Ingress, bundled Postgres/Redis/RabbitMQ/MinIO for a quick start or your managed services for production.

## Configuration

Everything the API reads is listed in [`apps/api/.env.example`](apps/api/.env.example). Deskflow adds a few optional settings, all with safe defaults:

| Variable                                      | Default                     | What it does                                                |
| --------------------------------------------- | --------------------------- | ----------------------------------------------------------- |
| `API_ANON_RATE_LIMIT` / `API_USER_RATE_LIMIT` | `30/minute` / `1500/minute` | API rate limits                                             |
| `DATABASE_CONN_MAX_AGE`                       | `60`                        | Seconds a database connection is reused                     |
| `DATABASE_JIT`                                | `0`                         | `1` keeps Postgres JIT on (off is faster for short queries) |
| `SECURE_HSTS_SECONDS`                         | one year over https         | `0` turns HSTS off                                          |
| `ALLOW_DEMO_SEED`                             | `0`                         | Lets the demo seed run outside DEBUG; never in production   |

SSO (OIDC, SAML), email and sign-in options are set in the admin app; branding in each workspace's Settings → Branding.

## Tests and checks

```bash
# backend, with your own throwaway test database
docker exec -e TEST_DB_NAME=test_deskflow_me plane-api-1 python -m pytest -q --create-db plane/support/tests
# frontend type check (needs about 3 GB of RAM)
cd apps/web && NODE_OPTIONS=--max-old-space-size=3072 npx tsc --noEmit -p .
# lint, as the commit hook runs it
pnpm exec oxlint --deny-warnings <files>
```

The Deskflow modules have 767 backend tests, and every file Deskflow touches passes oxlint with no warnings.

## Project layout

```text
apps/
  api/        Django REST API, Celery workers and the Deskflow modules (plane/<module>/)
  web/        main web app (React Router 7, MobX, SWR)
  admin/      instance admin: SSO, email, sign-in options
  space/      public pages
  live/       collaborative editing and live events
  proxy/      Caddy configuration
packages/     shared blocks, types, constants, i18n, editor, hooks, services, utils
docs/ops/     deploy, backup, security and upgrade runbooks
tools/
  jira-import/  read-only Jira export and field mapping
  loadtest/     seed and load-test scripts
```

## Roadmap

Next up:

- Load testing at 50,000 items and 200 concurrent users, with published performance budgets.
- Approval steps inside workflows (sign-off before a status change).
- Page comments, page templates and sharing a single page.
- Dashboards you build from widgets.
- Portal request forms with conditional fields, and problem and change records.
- AI assist for support (summaries, suggested replies, duplicate detection) and two-way Slack.
- A UI refresh: theme presets, density settings and new views.

## Credits and license

Deskflow is built on **[Plane](https://github.com/makeplane/plane)** Community Edition by Plane Software, Inc. and contributors. Plane provides the core: workspaces, projects, work items, cycles, modules, pages, views and the editor. Deskflow adds the modules listed above.

Like Plane, Deskflow is licensed under the **GNU Affero General Public License v3.0**; see [`LICENSE.txt`](LICENSE.txt). If you run a modified version as a network service, you must offer its source code to its users. The original copyright notices are kept in every file.
