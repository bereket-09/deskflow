/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import { InboxOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { cn } from "@plane/utils";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";

export function SupportHeader() {
  const { workspaceSlug } = useParams();
  const pathname = usePathname();
  const base = `/${workspaceSlug?.toString()}/support`;
  const tabs = [
    { href: `${base}/`, label: "Queue", active: pathname === `${base}/` || pathname === base },
    { href: `${base}/customers/`, label: "Customers", active: pathname.startsWith(`${base}/customers`) },
    { href: `${base}/dashboard/`, label: "Dashboard", active: pathname.startsWith(`${base}/dashboard`) },
    { href: `${base}/reports/`, label: "SLA report", active: pathname.startsWith(`${base}/reports`) },
    { href: `${base}/incidents/`, label: "Incidents", active: pathname.startsWith(`${base}/incidents`) },
    { href: `${base}/status-page/`, label: "Status page", active: pathname.startsWith(`${base}/status-page`) },
    { href: `${base}/csat/`, label: "CSAT", active: pathname.startsWith(`${base}/csat`) },
    { href: `${base}/knowledge/`, label: "Knowledge", active: pathname.startsWith(`${base}/knowledge`) },
    { href: `${base}/team/`, label: "Team", active: pathname.startsWith(`${base}/team`) },
    { href: `${base}/handover/`, label: "Handover", active: pathname.startsWith(`${base}/handover`) },
    { href: `${base}/sla/`, label: "SLA", active: pathname.startsWith(`${base}/sla`) },
    { href: `${base}/settings/`, label: "Settings", active: pathname.startsWith(`${base}/settings`) },
  ];
  return (
    <Header>
      <Header.LeftItem className="max-w-full min-w-0">
        {/* fork: in a narrow window the tabs scroll sideways instead of running off the edge */}
        <div className="flex min-w-0 items-center gap-4">
          <div className="shrink-0">
            <Breadcrumbs>
              <Breadcrumbs.Item
                component={<BreadcrumbLink label="Support" icon={<InboxOutline className="size-4 text-tertiary" />} />}
              />
            </Breadcrumbs>
          </div>
          <nav className="flex min-w-0 items-center gap-1 overflow-x-auto [scrollbar-width:none]">
            {tabs.map((tab) => (
              <Link
                key={tab.href}
                href={tab.href}
                ref={tab.active ? (el) => el?.scrollIntoView({ block: "nearest", inline: "nearest" }) : undefined}
                className={cn(
                  "shrink-0 rounded-md px-2.5 py-1 text-13 font-medium whitespace-nowrap transition-colors",
                  tab.active
                    ? "bg-layer-2 text-primary"
                    : "text-tertiary hover:bg-layer-transparent-hover hover:text-primary"
                )}
              >
                {tab.label}
              </Link>
            ))}
          </nav>
        </div>
      </Header.LeftItem>
    </Header>
  );
}
