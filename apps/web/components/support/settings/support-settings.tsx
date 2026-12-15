/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { API_BASE_URL } from "@plane/constants";
import { cn } from "@plane/utils";
import type { TCannedResponse, TSupportDesk } from "@/services/support.service";
import { supportService } from "@/services/support.service";
import {
  Card,
  Checkbox,
  EmptyState,
  Field,
  Modal,
  PRIORITY_OPTIONS,
  SelectInput,
  TextArea,
  TextInput,
  errorText,
  timeAgo,
} from "../ui";

export function SupportSettings() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data: desks, mutate } = useSWR(slug ? ["support-desks", slug] : null, () => supportService.listDesks(slug));
  const [selected, setSelected] = useState<string>("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!selected && desks?.length) setSelected(desks[0].id);
  }, [desks, selected]);

  const desk = desks?.find((d) => d.id === selected);

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-5 p-6">
      <div className="flex items-center gap-3">
        <div>
          <h1 className="text-18 font-semibold text-primary">Support settings</h1>
          <p className="text-13 text-tertiary">Support desks, email intake and reply templates.</p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          {desks && desks.length > 1 && (
            <SelectInput className="w-52" value={selected} onChange={(e) => setSelected(e.target.value)}>
              {desks.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.display_name || d.project_name}
                </option>
              ))}
            </SelectInput>
          )}
          <Button variant="secondary" size="md" stretch="auto" label="New desk" onClick={() => setCreating(true)} />
        </div>
      </div>

      {desks && desks.length === 0 && (
        <EmptyState
          title="No support desk yet"
          body="A desk turns one of your projects into a support queue with a client portal and email intake. Tickets stay normal work items, so they link to dev work."
          action={
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label="Create a desk"
              onClick={() => setCreating(true)}
            />
          }
        />
      )}

      {desk && <DeskSettings key={desk.id} desk={desk} onSaved={() => void mutate()} />}
      <CannedResponses deskId={desk?.id} />

      <CreateDeskModal
        open={creating}
        existingProjects={desks?.map((d) => d.project) ?? []}
        onClose={() => setCreating(false)}
        onCreated={(d) => {
          setCreating(false);
          setSelected(d.id);
          void mutate();
        }}
      />
    </div>
  );
}

function DeskSettings({ desk, onSaved }: { desk: TSupportDesk; onSaved: () => void }) {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [form, setForm] = useState<TSupportDesk>({ ...desk, imap_password: "" });
  const [saving, setSaving] = useState(false);
  const { data: states } = useSWR(["support-states", slug, desk.project], () =>
    supportService.listStates(slug, desk.project)
  );
  const { data: log } = useSWR(["support-inbound", slug, desk.id], () => supportService.inboundLog(slug, desk.id), {
    refreshInterval: 60_000,
  });

  const set = <K extends keyof TSupportDesk>(key: K, value: TSupportDesk[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  const save = async () => {
    setSaving(true);
    const payload: Partial<TSupportDesk> = {
      display_name: form.display_name,
      is_enabled: form.is_enabled,
      portal_enabled: form.portal_enabled,
      waiting_state: form.waiting_state || null,
      reopen_state: form.reopen_state || null,
      default_priority: form.default_priority,
      email_address: form.email_address || null,
      imap_host: form.imap_host,
      imap_port: Number(form.imap_port) || 993,
      imap_username: form.imap_username,
      imap_folder: form.imap_folder || "INBOX",
      imap_use_ssl: form.imap_use_ssl,
      accept_unknown_senders: form.accept_unknown_senders,
    };
    if (form.imap_password) payload.imap_password = form.imap_password;
    try {
      await supportService.updateDesk(slug, desk.id, payload);
      setToast({ type: "success", title: "Saved", message: "Desk settings updated" });
      setForm((f) => ({ ...f, imap_password: "" }));
      onSaved();
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  const webhookUrl = `${API_BASE_URL}/api/support/inbound/${desk.id}/`;

  return (
    <>
      <Card
        title={`Desk · ${desk.project_name} (${desk.project_identifier})`}
        actions={<Button variant="primary" size="sm" stretch="auto" label="Save" loading={saving} onClick={save} />}
      >
        <div className="grid grid-cols-2 gap-4">
          <Field label="Name clients see" hint="Shown in the portal and as the email sender name.">
            <TextInput
              value={form.display_name}
              onChange={(e) => set("display_name", e.target.value)}
              placeholder={desk.project_name}
            />
          </Field>
          <Field label="Default priority for new tickets">
            <SelectInput value={form.default_priority} onChange={(e) => set("default_priority", e.target.value)}>
              {PRIORITY_OPTIONS.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            label="“Waiting on customer” state"
            hint="Tickets here show “Waiting on you” in the portal. A client reply moves them on."
          >
            <SelectInput
              value={form.waiting_state ?? ""}
              onChange={(e) => set("waiting_state", e.target.value || null)}
            >
              <option value="">— Not set —</option>
              {states?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            label="State after a client replies"
            hint="Also used to reopen resolved tickets when the client writes back."
          >
            <SelectInput value={form.reopen_state ?? ""} onChange={(e) => set("reopen_state", e.target.value || null)}>
              <option value="">— Project default —</option>
              {states?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </SelectInput>
          </Field>
        </div>
        <div className="mt-4 flex flex-col gap-3">
          <Checkbox checked={form.is_enabled} onChange={(v) => set("is_enabled", v)} label="Desk enabled" />
          <Checkbox
            checked={form.portal_enabled}
            onChange={(v) => set("portal_enabled", v)}
            label="Clients can use the portal for this desk"
            hint="Raise tickets, follow progress and reply."
          />
        </div>
      </Card>

      <Card title="Inbound email">
        <div className="grid grid-cols-2 gap-4">
          <Field label="Support address" hint="Replies go out from this address, and client replies thread back.">
            <TextInput
              type="email"
              value={form.email_address ?? ""}
              onChange={(e) => set("email_address", e.target.value)}
              placeholder="support@yourcompany.com"
            />
          </Field>
          <div className="flex items-end">
            <Checkbox
              checked={form.accept_unknown_senders}
              onChange={(v) => set("accept_unknown_senders", v)}
              label="Accept email from unknown senders"
              hint="Off: only known contacts and customer domains can open tickets."
            />
          </div>
        </div>

        <h4 className="mt-5 mb-2 text-12 font-semibold tracking-wide text-tertiary uppercase">
          Option A · Read a mailbox (IMAP)
        </h4>
        <div className="grid grid-cols-4 gap-3">
          <div className="col-span-2">
            <Field label="IMAP host">
              <TextInput
                value={form.imap_host}
                onChange={(e) => set("imap_host", e.target.value)}
                placeholder="imap.gmail.com"
              />
            </Field>
          </div>
          <Field label="Port">
            <TextInput
              type="number"
              value={form.imap_port}
              onChange={(e) => set("imap_port", Number(e.target.value))}
            />
          </Field>
          <Field label="Folder">
            <TextInput value={form.imap_folder} onChange={(e) => set("imap_folder", e.target.value)} />
          </Field>
          <div className="col-span-2">
            <Field label="Username">
              <TextInput
                value={form.imap_username}
                onChange={(e) => set("imap_username", e.target.value)}
                autoComplete="off"
              />
            </Field>
          </div>
          <div className="col-span-2">
            <Field
              label="Password / app password"
              hint={desk.has_imap_password ? "Saved. Leave empty to keep it." : "Stored encrypted."}
            >
              <TextInput
                type="password"
                value={form.imap_password ?? ""}
                onChange={(e) => set("imap_password", e.target.value)}
                autoComplete="new-password"
                placeholder={desk.has_imap_password ? "••••••••" : ""}
              />
            </Field>
          </div>
        </div>
        <div className="mt-3">
          <Checkbox checked={form.imap_use_ssl} onChange={(v) => set("imap_use_ssl", v)} label="Use SSL/TLS" />
        </div>
        <p className="mt-2 text-12 text-tertiary">
          Checked every minute. Messages are marked read only after they are saved.
        </p>

        <h4 className="mt-5 mb-2 text-12 font-semibold tracking-wide text-tertiary uppercase">
          Option B · Forward from a mail service (webhook)
        </h4>
        <p className="mb-2 text-12 text-tertiary">
          For Mailgun, Postmark, SES or Cloudflare Email Routing: POST the raw message to this URL with the header
          <code className="mx-1 rounded bg-layer-2 px-1">X-Support-Secret</code>.
        </p>
        <div className="grid grid-cols-2 gap-3">
          <CopyField label="Webhook URL" value={webhookUrl} />
          <CopyField label="Secret" value={desk.inbound_webhook_secret} secret />
        </div>
      </Card>

      <Card title="Recent inbound email">
        {log?.results.length ? (
          <table className="w-full text-12">
            <tbody>
              {log.results.slice(0, 15).map((m) => (
                <tr key={m.id} className="border-b border-subtle last:border-0">
                  <td className="py-1.5 pr-3 text-tertiary">{timeAgo(m.created_at)}</td>
                  <td className="py-1.5 pr-3 text-secondary">{m.from_address}</td>
                  <td className="max-w-xs truncate py-1.5 pr-3 text-primary">{m.subject}</td>
                  <td className="py-1.5">
                    <span
                      className={cn(
                        "rounded px-1.5 py-0.5",
                        m.status === "failed"
                          ? "bg-danger-subtle text-danger-primary"
                          : m.status.startsWith("ignored")
                            ? "bg-layer-2 text-tertiary"
                            : "bg-success-subtle text-success-primary"
                      )}
                      title={m.error || undefined}
                    >
                      {m.status.replace(/_/g, " ")}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="text-13 text-tertiary">No email received yet.</p>
        )}
      </Card>
    </>
  );
}

function CopyField({ label, value, secret }: { label: string; value: string; secret?: boolean }) {
  const [shown, setShown] = useState(!secret);
  return (
    <Field label={label}>
      <div className="flex gap-2">
        <TextInput readOnly value={shown ? value : "•".repeat(24)} onFocus={(e) => shown && e.target.select()} />
        {secret && (
          <Button
            variant="ghost"
            size="md"
            stretch="auto"
            label={shown ? "Hide" : "Show"}
            onClick={() => setShown(!shown)}
          />
        )}
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          label="Copy"
          onClick={() => {
            void navigator.clipboard.writeText(value);
            setToast({ type: "success", title: "Copied", message: label });
          }}
        />
      </div>
    </Field>
  );
}

function CreateDeskModal({
  open,
  existingProjects,
  onClose,
  onCreated,
}: {
  open: boolean;
  existingProjects: string[];
  onClose: () => void;
  onCreated: (desk: TSupportDesk) => void;
}) {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data: projects } = useSWR(open ? ["support-projects", slug] : null, () => supportService.listProjects(slug));
  const [project, setProject] = useState("");
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const available = (projects ?? []).filter((p) => !existingProjects.includes(p.id));

  const submit = async () => {
    setSaving(true);
    try {
      const desk = await supportService.createDesk(slug, { project, display_name: name.trim() });
      setToast({ type: "success", title: "Desk created", message: "Set the waiting state and email next." });
      onCreated(desk);
    } catch (err) {
      setToast({ type: "error", title: "Could not create desk", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="New support desk"
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Create desk"
            loading={saving}
            disabled={!project}
            onClick={submit}
          />
        </>
      }
    >
      <Field label="Project" hint="Tickets become work items in this project.">
        <SelectInput value={project} onChange={(e) => setProject(e.target.value)}>
          <option value="">Choose a project…</option>
          {available.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.identifier})
            </option>
          ))}
        </SelectInput>
      </Field>
      <Field label="Name clients see">
        <TextInput value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Acme Ops Support" />
      </Field>
    </Modal>
  );
}

function CannedResponses({ deskId }: { deskId?: string }) {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { data, mutate } = useSWR(slug ? ["support-canned", slug] : null, () => supportService.listCanned(slug));
  const [editing, setEditing] = useState<Partial<TCannedResponse> | null>(null);
  const [saving, setSaving] = useState(false);

  const save = async () => {
    if (!editing) return;
    setSaving(true);
    try {
      const payload = {
        title: editing.title,
        shortcut: editing.shortcut,
        body_html: editing.body_html,
        desk: editing.desk ?? null,
      };
      if (editing.id) await supportService.updateCanned(slug, editing.id, payload);
      else await supportService.createCanned(slug, payload);
      setEditing(null);
      void mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not save template", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  const remove = async (id: string) => {
    await supportService.deleteCanned(slug, id);
    void mutate();
  };

  return (
    <Card
      title="Reply templates"
      actions={
        <Button
          variant="secondary"
          size="sm"
          stretch="auto"
          label="New template"
          onClick={() => setEditing({ title: "", shortcut: "", body_html: "", desk: null })}
        />
      }
    >
      {data?.length ? (
        <ul className="-my-2 divide-y divide-[var(--border-color-subtle,transparent)]">
          {data.map((c) => (
            <li key={c.id} className="flex items-start gap-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="text-13 font-medium text-primary">
                  {c.title}
                  {c.shortcut && (
                    <code className="ml-2 rounded bg-layer-2 px-1 text-11 text-secondary">{c.shortcut}</code>
                  )}
                  {c.desk && c.desk === deskId && <span className="ml-2 text-11 text-tertiary">this desk only</span>}
                </p>
                <p className="line-clamp-2 text-12 text-tertiary">{c.body_html.replace(/<[^>]+>/g, " ")}</p>
              </div>
              <button
                type="button"
                className="text-12 text-accent-primary hover:underline"
                onClick={() => setEditing(c)}
              >
                Edit
              </button>
              <button
                type="button"
                className="text-12 text-tertiary hover:text-danger-primary"
                onClick={() => remove(c.id)}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-13 text-tertiary">No templates yet.</p>
      )}
      <Modal
        open={!!editing}
        onClose={() => setEditing(null)}
        title={editing?.id ? "Edit template" : "New template"}
        footer={
          <>
            <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={() => setEditing(null)} />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label="Save"
              loading={saving}
              disabled={!editing?.title || !editing?.body_html}
              onClick={save}
            />
          </>
        }
      >
        <div className="grid grid-cols-[1fr_140px] gap-3">
          <Field label="Title">
            <TextInput
              value={editing?.title ?? ""}
              onChange={(e) => setEditing((c) => ({ ...c, title: e.target.value }))}
            />
          </Field>
          <Field label="Shortcut">
            <TextInput
              value={editing?.shortcut ?? ""}
              onChange={(e) => setEditing((c) => ({ ...c, shortcut: e.target.value }))}
              placeholder="/ack"
            />
          </Field>
        </div>
        <Field label="Reply text" hint="Plain text. Blank lines start new paragraphs.">
          <TextArea
            rows={6}
            value={(editing?.body_html ?? "")
              .replace(/<\/p><p>/g, "\n\n")
              .replace(/<br\s*\/?>/g, "\n")
              .replace(/<[^>]+>/g, "")}
            onChange={(e) =>
              setEditing((c) => ({
                ...c,
                body_html: e.target.value
                  .split(/\n{2,}/)
                  .map((p) => `<p>${p.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/\n/g, "<br>")}</p>`)
                  .join(""),
              }))
            }
          />
        </Field>
        <Checkbox
          checked={!!editing?.desk}
          onChange={(v) => setEditing((c) => ({ ...c, desk: v ? (deskId ?? null) : null }))}
          label="Only for the selected desk"
        />
      </Modal>
    </Card>
  );
}
