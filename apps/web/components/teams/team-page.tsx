/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { StatusLozenge } from "@/components/common/status-lozenge";
import { jqlService } from "@/services/jql.service";
import type { TJqlSearchResponse } from "@/services/jql.service";
import { teamsService } from "@/services/teams.service";

const PAGE = 50;

export function TeamPage() {
  const { workspaceSlug, teamId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const id = teamId?.toString() ?? "";
  const { data: team, error } = useSWR(
    slug && id ? `TEAM_${slug}_${id}` : null,
    () => teamsService.retrieve(slug, id),
    {
      revalidateOnFocus: false,
      shouldRetryOnError: false,
    }
  );
  const [result, setResult] = useState<TJqlSearchResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    if (!team?.jql) return;
    setFailed(false);
    jqlService
      .search(slug, { jql: team.jql, start_at: offset, max_results: PAGE })
      .then(setResult)
      .catch(() => setFailed(true));
  }, [slug, team?.jql, offset]);

  if (error)
    return (
      <div className="p-6 text-13 text-tertiary">This team does not exist, or none of its projects are yours.</div>
    );
  if (!team) return <div className="p-6 text-13 text-tertiary">Loading…</div>;

  const byId = new Map(team.projects.map((p) => [p.id, p]));

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 p-6">
      <div>
        <h1 className="text-18 font-semibold text-primary">{team.name}</h1>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
          {team.projects.map((p) => (
            <Link
              key={p.id}
              href={`/${slug}/projects/${p.id}/issues/`}
              className="text-13 text-secondary hover:text-primary hover:underline"
            >
              {p.identifier} <span className="text-tertiary">{p.name}</span>
            </Link>
          ))}
        </div>
      </div>

      <div className="flex items-center justify-between">
        <h2 className="text-14 font-semibold text-primary">
          Work items{result ? <span className="font-normal ml-2 text-tertiary">{result.total}</span> : null}
        </h2>
        {team.jql && (
          <Link
            href={`/${slug}/search/?jql=${encodeURIComponent(team.jql)}`}
            className="text-13 text-secondary hover:text-primary hover:underline"
          >
            Open in the issue navigator
          </Link>
        )}
      </div>

      {failed && (
        <p className="text-13 text-tertiary">Work items are not available for your role. Open a project instead.</p>
      )}
      {result && result.issues.length === 0 && <p className="text-13 text-tertiary">No work items yet.</p>}
      {result && result.issues.length > 0 && (
        <table className="w-full text-left text-13">
          <tbody className="divide-y divide-subtle">
            {result.issues.map((issue) => (
              <tr key={issue.id} className="hover:bg-layer-1-hover">
                <td className="w-24 py-2 pr-3 whitespace-nowrap text-secondary">
                  <Link href={`/${slug}/browse/${issue.key}/`} className="hover:underline">
                    {issue.key}
                  </Link>
                </td>
                <td className="py-2 pr-3">
                  <Link href={`/${slug}/browse/${issue.key}/`} className="text-primary hover:underline">
                    {issue.name}
                  </Link>
                </td>
                <td className="hidden w-28 py-2 pr-3 text-tertiary md:table-cell">
                  {byId.get(issue.project_id)?.name}
                </td>
                <td className="w-40 py-2 pr-3 text-right">
                  {issue.state && <StatusLozenge name={issue.state.name} group={issue.state.group} />}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {result && result.total > PAGE && (
        <div className="flex items-center gap-3 text-13 text-secondary">
          <button
            type="button"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE))}
            className="hover:text-primary disabled:opacity-40"
          >
            Previous
          </button>
          <span className="text-tertiary">
            {offset + 1}–{Math.min(offset + PAGE, result.total)} of {result.total}
          </span>
          <button
            type="button"
            disabled={offset + PAGE >= result.total}
            onClick={() => setOffset(offset + PAGE)}
            className="hover:text-primary disabled:opacity-40"
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
}
