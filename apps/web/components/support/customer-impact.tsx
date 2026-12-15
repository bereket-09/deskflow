/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import Link from "next/link";
import useSWR from "swr";
import { Popover, PopoverContent, PopoverTrigger } from "@makeplane/propel/components/popover";
import { supportService } from "@/services/support.service";

type Props = { workspaceSlug: string; issueId: string };

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/**
 * "Customer impact: 3 customers, 5 tickets" for an internal work item, from the support tickets linked to it.
 * Hidden when nothing is linked (and for tickets themselves). The popover lists customers and tickets.
 */
export function CustomerImpactRow({ workspaceSlug, issueId }: Props) {
  const { data } = useSWR(
    ["customer-impact", workspaceSlug, issueId],
    () => supportService.issueCustomerImpact(workspaceSlug, issueId).catch(() => null),
    { revalidateOnFocus: false }
  );
  if (!data || data.is_ticket || data.ticket_count === 0) return null;

  return (
    <div className="flex items-center gap-2 text-13" data-testid="customer-impact">
      <span className="text-tertiary">Customer impact</span>
      <Popover>
        <PopoverTrigger
          render={<button type="button" className="font-medium text-primary hover:underline" />}
          aria-label="Show affected customers and tickets"
        >
          {plural(data.customer_count, "customer")}, {plural(data.ticket_count, "ticket")}
        </PopoverTrigger>
        <PopoverContent side="bottom" align="start" sideOffset={6}>
          <div className="shadow-lg w-80 rounded-md border border-subtle bg-surface-1 py-2 text-13">
            {data.customers.length > 0 && (
              <>
                <div className="px-3 pb-1 text-11 font-medium tracking-wide text-tertiary uppercase">Customers</div>
                {data.customers.map((c) => (
                  <Link
                    key={c.id}
                    href={`/${workspaceSlug}/support/customers/${c.id}/`}
                    className="flex items-center justify-between px-3 py-1 text-primary hover:bg-layer-1"
                  >
                    <span className="truncate">{c.name}</span>
                    <span className="text-12 text-tertiary">
                      {c.open_ticket_count} open / {plural(c.ticket_count, "ticket")}
                    </span>
                  </Link>
                ))}
              </>
            )}
            <div className="px-3 pt-2 pb-1 text-11 font-medium tracking-wide text-tertiary uppercase">Tickets</div>
            <div className="max-h-56 overflow-y-auto">
              {data.tickets.map((t) => (
                <Link
                  key={t.id}
                  href={`/${workspaceSlug}/browse/${t.key}/`}
                  className="flex items-center gap-2 px-3 py-1 hover:bg-layer-1"
                >
                  <span className="font-mono w-16 shrink-0 text-12 text-tertiary">{t.key}</span>
                  <span
                    className={`min-w-0 flex-1 truncate ${t.is_open ? "text-primary" : "text-tertiary line-through"}`}
                  >
                    {t.name}
                  </span>
                  <span className="shrink-0 text-12 text-tertiary">{t.customer_name ?? ""}</span>
                </Link>
              ))}
            </div>
          </div>
        </PopoverContent>
      </Popover>
    </div>
  );
}
