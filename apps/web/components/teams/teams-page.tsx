/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { mutate } from "swr";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { Checkbox, Field, TextInput } from "@/components/support/ui";
import type { TTeam, TTeamProject } from "@/services/teams.service";
import { teamsKey, teamsService, useTeams } from "@/services/teams.service";

type EditorProps = {
  team: TTeam | null;
  candidates: TTeamProject[];
  onDone: () => void;
};

function TeamEditor({ team, candidates, onDone }: EditorProps) {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [name, setName] = useState(team?.name ?? "");
  const [selected, setSelected] = useState<string[]>(team?.projects.map((p) => p.id) ?? []);
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      if (team) await teamsService.update(slug, team.id, { name, project_ids: selected });
      else await teamsService.create(slug, { name, project_ids: selected });
      await mutate(teamsKey(slug));
      onDone();
    } catch (err) {
      const message = (err as { name?: string; detail?: string })?.name ?? (err as { detail?: string })?.detail;
      setToast({ type: "error", title: "Could not save the team", message: String(message ?? "Try again") });
    } finally {
      setSaving(false);
    }
  };

  const toggle = (id: string, on: boolean) => setSelected((cur) => (on ? [...cur, id] : cur.filter((x) => x !== id)));

  return (
    <div className="flex max-w-xl flex-col gap-4 py-3">
      <Field label="Team name">
        {/* oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor) */}
        <TextInput value={name} onChange={(e) => setName(e.target.value)} placeholder="Customers" autoFocus />
      </Field>
      <div className="flex flex-col gap-2">
        <span className="text-12 font-medium text-secondary">Projects</span>
        <div className="grid grid-cols-2 gap-x-6 gap-y-1.5">
          {candidates.map((p) => (
            <Checkbox
              key={p.id}
              checked={selected.includes(p.id)}
              onChange={(on) => toggle(p.id, on)}
              label={`${p.identifier} · ${p.name}`}
            />
          ))}
        </div>
        <span className="text-11 text-tertiary">
          A project is in one team. Ticking it here moves it out of its old team.
        </span>
      </div>
      <div className="flex items-center gap-2">
        <Button
          variant="primary"
          size="sm"
          stretch="auto"
          label="Save"
          loading={saving}
          disabled={!name.trim()}
          onClick={save}
        />
        <Button variant="ghost" size="sm" stretch="auto" label="Cancel" onClick={onDone} />
      </div>
    </div>
  );
}

export function TeamsPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data } = useTeams(slug);
  const [editing, setEditing] = useState<string | "new" | null>(null);

  if (!data) return <div className="p-6 text-13 text-tertiary">Loading teams…</div>;

  // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
  const candidates = [...data.teams.flatMap((t) => t.projects), ...data.ungrouped_projects].sort((a, b) =>
    a.identifier.localeCompare(b.identifier)
  );

  const remove = async (team: TTeam) => {
    if (!window.confirm(`Delete the team "${team.name}"? Its projects stay, they just lose the grouping.`)) return;
    await teamsService.remove(slug, team.id);
    await mutate(teamsKey(slug));
  };

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-2 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-18 font-semibold text-primary">Teams</h1>
          <p className="text-13 text-tertiary">
            Group projects (for example Customers, Internal) to see work across them.
          </p>
        </div>
        {data.can_manage && editing === null && (
          <Button variant="primary" size="sm" stretch="auto" label="New team" onClick={() => setEditing("new")} />
        )}
      </div>

      {editing === "new" && <TeamEditor team={null} candidates={candidates} onDone={() => setEditing(null)} />}

      <ul className="divide-y divide-subtle">
        {data.teams.map((team) =>
          editing === team.id ? (
            <li key={team.id}>
              <TeamEditor team={team} candidates={candidates} onDone={() => setEditing(null)} />
            </li>
          ) : (
            <li key={team.id} className="flex items-center gap-3 py-3">
              <div className="min-w-0 flex-1">
                <Link href={`/${slug}/teams/${team.id}/`} className="text-14 font-medium text-primary hover:underline">
                  {team.name}
                </Link>
                <div className="truncate text-12 text-tertiary">
                  {team.projects.length ? team.projects.map((p) => p.identifier).join(", ") : "No projects"}
                </div>
              </div>
              {data.can_manage && (
                <>
                  <Button variant="ghost" size="sm" stretch="auto" label="Edit" onClick={() => setEditing(team.id)} />
                  <Button variant="ghost" size="sm" stretch="auto" label="Delete" onClick={() => void remove(team)} />
                </>
              )}
            </li>
          )
        )}
      </ul>

      {data.ungrouped_projects.length > 0 && (
        <p className="pt-3 text-12 text-tertiary">
          Not in a team: {data.ungrouped_projects.map((p) => p.identifier).join(", ")}
        </p>
      )}
      {data.teams.length === 0 && editing !== "new" && (
        <p className="py-6 text-13 text-tertiary">
          {data.can_manage ? "No teams yet. Create one to group your projects in the sidebar." : "No teams yet."}
        </p>
      )}
    </div>
  );
}
