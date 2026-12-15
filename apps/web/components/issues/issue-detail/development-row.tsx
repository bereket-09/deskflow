/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { LinkOutline } from "@makeplane/propel/icons";
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { vcsService } from "@/services/vcs.service";
import type { TVcsLink } from "@/services/vcs.service";

type Props = { workspaceSlug: string; issueId: string };

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const PR_STATE_LABEL: Record<string, string> = { open: "open", merged: "merged", closed: "closed", draft: "draft" };

/** Pull request / merge request state: grey open and draft, green merged, muted closed. */
const stateClass = (state: string) =>
  state === "merged"
    ? "bg-[#E3FCEF] text-[#006644]"
    : state === "open"
      ? "bg-[#DEEBFF] text-[#0747A6]"
      : "bg-[#DFE1E6] text-[#42526E]";

function LinkRow({ link }: { link: TVcsLink }) {
  const label =
    link.kind === "pull_request"
      ? `#${link.ref} ${link.title}`
      : link.kind === "commit"
        ? `${link.ref.slice(0, 7)} ${link.title}`
        : link.ref;
  // Payload text is rendered as plain text by React; only http(s) URLs are ever linked (the API drops the rest)
  const text = (
    <>
      <span className="truncate">{label}</span>
      {link.kind === "pull_request" && link.state && (
        <span className={`ml-2 shrink-0 rounded px-1.5 text-11 ${stateClass(link.state)}`}>
          {PR_STATE_LABEL[link.state] ?? link.state}
        </span>
      )}
    </>
  );
  return (
    <li className="flex items-center py-0.5 text-13">
      {link.url ? (
        <a
          href={link.url}
          target="_blank"
          rel="noopener noreferrer"
          className="flex min-w-0 items-center text-accent-primary hover:underline"
          title={link.author ? `${link.author} · ${link.repo}` : link.repo}
        >
          {text}
        </a>
      ) : (
        <span className="flex min-w-0 items-center text-primary">{text}</span>
      )}
    </li>
  );
}

function Group({ title, links }: { title: string; links: TVcsLink[] }) {
  if (links.length === 0) return null;
  return (
    <div className="mt-1">
      <div className="text-12 text-tertiary">{title}</div>
      <ul className="flex flex-col">
        {links.map((l) => (
          <LinkRow key={l.id} link={l} />
        ))}
      </ul>
    </div>
  );
}

/**
 * Jira-style "Development" row: "2 branches · 5 commits · 1 pull request (open)", expandable to the links.
 * Draws nothing when the item has no links, and nothing for customers (the API answers 404 for them).
 */
export const DevelopmentRow = observer(function DevelopmentRow({ workspaceSlug, issueId }: Props) {
  const [open, setOpen] = useState(false);
  const { data } = useSWR(["VCS_LINKS", workspaceSlug, issueId], () => vcsService.issueLinks(workspaceSlug, issueId), {
    shouldRetryOnError: false,
    revalidateOnFocus: false,
  });
  if (!data) return null;
  const { branches, commits, pull_requests } = data.counts;
  if (branches + commits + pull_requests === 0) return null;

  const parts = [
    branches ? plural(branches, "branch", "branches") : null,
    commits ? plural(commits, "commit", "commits") : null,
    pull_requests
      ? `${plural(pull_requests, "pull request", "pull requests")}${
          data.pull_requests[0]?.state
            ? ` (${PR_STATE_LABEL[data.pull_requests[0].state] ?? data.pull_requests[0].state})`
            : ""
        }`
      : null,
  ].filter(Boolean);

  return (
    <SidebarPropertyListItem icon={LinkOutline} label="Development">
      <div className="flex w-full min-w-0 flex-col px-2">
        <button
          type="button"
          className="text-left text-13 text-primary hover:underline"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {parts.join(" · ")}
        </button>
        {open && (
          <div className="mt-1">
            <Group title="Pull requests" links={data.pull_requests} />
            <Group title="Branches" links={data.branches} />
            <Group title="Commits" links={data.commits} />
          </div>
        )}
      </div>
    </SidebarPropertyListItem>
  );
});
