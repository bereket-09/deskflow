/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { supportService } from "@/services/support.service";
import type { TAgentAvailability, TRegion } from "@/services/support.service";
import { Checkbox, Field, Modal, SelectInput, TextInput, errorText } from "../ui";

const ZONES: Record<string, string> = { APAC: "Asia/Singapore", EMEA: "Europe/Brussels", LATAM: "America/Bogota" };

function SkillsEditor({ agent, onSave }: { agent: TAgentAvailability; onSave: (skills: string[]) => void }) {
  const [text, setText] = useState(agent.skills.join(", "));
  return (
    <TextInput
      className="w-56"
      value={text}
      placeholder="skills, e.g. billing, sms"
      aria-label={`Skills of ${agent.name}`}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => {
        const next = text
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        if (next.join(",") !== agent.skills.join(",")) onSave(next);
      }}
    />
  );
}

function RegionCard({
  region,
  slug,
  agents,
  reload,
}: {
  region: TRegion;
  slug: string;
  agents: TAgentAvailability[];
  reload: () => void;
}) {
  const [user, setUser] = useState("");
  const [level, setLevel] = useState("l1");
  const [rotation, setRotation] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [weeks, setWeeks] = useState(4);
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      reload();
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    }
  };
  return (
    <section className="py-3">
      <div className="flex items-center gap-2">
        <h3 className="text-14 font-semibold text-primary">
          {region.code} <span className="font-normal text-tertiary">{region.name}</span>
        </h3>
        <span className="text-12 text-tertiary">
          {region.shift_start}-{region.shift_end} {region.time_zone}
        </span>
        <span className={region.is_open ? "text-12 text-success-primary" : "text-12 text-tertiary"}>
          {region.is_open ? "On shift now" : "Off shift"}
        </span>
        <button
          type="button"
          className="ml-auto text-12 text-tertiary hover:text-primary"
          onClick={() => void run(() => supportService.deleteRegion(slug, region.id))}
        >
          Remove region
        </button>
      </div>
      <ul className="mt-1 divide-y divide-subtle">
        {region.members.map((m) => (
          <li key={m.user} className="flex items-center gap-3 py-1 text-13">
            <span className="flex-1 text-primary">{m.name}</span>
            <span className="w-10 text-12 font-semibold text-secondary uppercase">{m.level}</span>
            <span className="w-28 text-12 text-tertiary">since {m.since}</span>
            <button
              type="button"
              className="text-12 text-tertiary hover:text-primary"
              onClick={() => void run(() => supportService.removeRegionMember(slug, region.id, m.user))}
            >
              Remove
            </button>
          </li>
        ))}
        {region.members.length === 0 && <li className="py-1 text-13 text-tertiary">Nobody assigned.</li>}
      </ul>
      <div className="mt-2 flex items-center gap-2">
        <SelectInput className="w-52" value={user} onChange={(e) => setUser(e.target.value)} aria-label="Person">
          <option value="">Move a person here…</option>
          {agents.map((a) => (
            <option key={a.user} value={a.user}>
              {a.name}
            </option>
          ))}
        </SelectInput>
        <SelectInput className="w-20" value={level} onChange={(e) => setLevel(e.target.value)} aria-label="Level">
          <option value="l1">L1</option>
          <option value="l2">L2</option>
          <option value="l3">L3 lead</option>
        </SelectInput>
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          label="Add"
          disabled={!user}
          onClick={() =>
            void run(async () => {
              await supportService.addRegionMember(slug, region.id, user, level);
              setUser("");
            })
          }
        />
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          label="On-call rotation"
          onClick={() => setRotation(true)}
        />
      </div>
      {region.shifts.length > 0 && (
        <p className="mt-2 text-12 text-tertiary">
          On call:{" "}
          {region.shifts
            .map(
              (s) =>
                `${s.name} ${new Date(s.starts_at).toLocaleDateString()}-${new Date(s.ends_at).toLocaleDateString()}`
            )
            .join(" · ")}
        </p>
      )}
      <Modal
        open={rotation}
        title={`On-call rotation for ${region.code}`}
        onClose={() => setRotation(false)}
        footer={
          <>
            <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={() => setRotation(false)} />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label="Create weekly shifts"
              disabled={picked.length === 0}
              onClick={() =>
                void run(async () => {
                  await supportService.makeRotation(slug, region.id, { users: picked, weeks });
                  setRotation(false);
                })
              }
            />
          </>
        }
      >
        <p className="text-12 text-tertiary">
          People take turns, one week each, starting now. On-call people get new tickets first while on shift.
        </p>
        {region.members.map((m) => (
          <Checkbox
            key={m.user}
            checked={picked.includes(m.user)}
            label={m.name}
            onChange={(v) => setPicked(v ? [...picked, m.user] : picked.filter((p) => p !== m.user))}
          />
        ))}
        <Field label="Weeks">
          <TextInput type="number" min={1} max={26} value={weeks} onChange={(e) => setWeeks(Number(e.target.value))} />
        </Field>
      </Modal>
    </section>
  );
}

export function TeamPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data: desks } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));
  const deskId = desks?.[0]?.id;
  const { data: auto, mutate: mutateAuto } = useSWR(deskId ? ["auto-assign", slug, deskId] : null, () =>
    supportService.getAutoAssign(slug, deskId as string)
  );
  const { data: agents, mutate: mutateAgents } = useSWR(slug ? ["support-availability", slug] : null, () =>
    supportService.availability(slug)
  );
  const { data: regions, mutate: mutateRegions } = useSWR(slug ? ["support-regions", slug] : null, () =>
    supportService.listRegions(slug)
  );
  const patch = async (agent: TAgentAvailability, data: Partial<TAgentAvailability>) => {
    try {
      await supportService.setAvailability(slug, { user: agent.user, ...data });
      void mutateAgents();
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    }
  };
  const addRegion = async (code: string) => {
    try {
      await supportService.createRegion(slug, { code, name: code, time_zone: ZONES[code] ?? "UTC" });
      void mutateRegions();
    } catch (err) {
      setToast({ type: "error", title: "Could not add the region", message: errorText(err) });
    }
  };
  const taken = new Set(regions?.map((r) => r.code));
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-8 p-6">
      <h1 className="text-18 font-semibold text-primary">Team and shifts</h1>
      <section>
        <h2 className="mb-1 text-14 font-semibold text-primary">Auto-assignment</h2>
        {deskId ? (
          <Checkbox
            checked={!!auto?.is_enabled}
            label="Assign new tickets automatically"
            hint="Picks an available agent on shift (the on-call person first), by matching skill and fewest open tickets."
            onChange={(v) =>
              void supportService
                .setAutoAssign(slug, deskId, v)
                .then(() => mutateAuto())
                .catch((e) => setToast({ type: "error", title: "Could not change", message: errorText(e) }))
            }
          />
        ) : (
          <p className="text-13 text-tertiary">Create a support desk first.</p>
        )}
      </section>
      <section>
        <h2 className="mb-1 text-14 font-semibold text-primary">Agents</h2>
        <ul className="divide-y divide-subtle">
          {agents?.map((a) => (
            <li key={a.user} className="flex items-center gap-3 py-1.5 text-13">
              <span className="min-w-0 flex-1 truncate text-primary">{a.name}</span>
              <SelectInput
                className="w-32"
                value={a.status}
                onChange={(e) => void patch(a, { status: e.target.value as TAgentAvailability["status"] })}
                aria-label={`Status of ${a.name}`}
              >
                <option value="available">Available</option>
                <option value="busy">Busy</option>
                <option value="offline">Offline</option>
              </SelectInput>
              <SkillsEditor key={a.skills.join(",")} agent={a} onSave={(skills) => void patch(a, { skills })} />
              <span className="flex items-center gap-1 text-12 text-tertiary">
                max
                <TextInput
                  className="w-16"
                  type="number"
                  min={1}
                  defaultValue={a.max_open_tickets}
                  onBlur={(e) =>
                    Number(e.target.value) !== a.max_open_tickets &&
                    void patch(a, { max_open_tickets: Number(e.target.value) })
                  }
                  aria-label={`Max open tickets of ${a.name}`}
                />
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-1 text-12 text-tertiary">Skills are matched against ticket labels.</p>
      </section>
      <section>
        <h2 className="mb-1 text-14 font-semibold text-primary">Regions and on-call</h2>
        <p className="text-12 text-tertiary">
          Moving someone to another region keeps their history. Without regions, every available agent can get tickets.
        </p>
        <div className="divide-y divide-subtle">
          {regions &&
            agents &&
            regions.map((r) => (
              <RegionCard key={r.id} region={r} slug={slug} agents={agents} reload={() => void mutateRegions()} />
            ))}
        </div>
        <div className="mt-2 flex items-center gap-2">
          {["APAC", "EMEA", "LATAM"]
            .filter((c) => !taken.has(c))
            .map((c) => (
              <Button
                key={c}
                variant="secondary"
                size="md"
                stretch="auto"
                label={`Add ${c}`}
                onClick={() => void addRegion(c)}
              />
            ))}
        </div>
      </section>
    </div>
  );
}
