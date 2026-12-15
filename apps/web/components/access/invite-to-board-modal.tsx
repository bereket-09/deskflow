/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
// hooks
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";
// services
import { accessService } from "@/services/access.service";
import type { TBoardInviteResult, TInviteKind } from "@/services/access.service";

type Props = {
  isOpen: boolean;
  onClose: () => void;
  onDone?: () => void;
  workspaceSlug: string;
  /** Board ticked when the dialog opens (the board the person is invited from). */
  defaultProjectId?: string;
};

const KINDS: { key: TInviteKind; title: string; text: string }[] = [
  {
    key: "customer",
    title: "Customer",
    text: "Guest: sees only the boards ticked below, can raise tickets and comment.",
  },
  { key: "staff", title: "Staff", text: "Member: works on the boards ticked below." },
];

const splitEmails = (raw: string) =>
  Array.from(
    new Set(
      raw
        .split(/[\s,;]+/)
        .map((e) => e.trim().toLowerCase())
        .filter(Boolean)
    )
  );

export const InviteToBoardModal = observer(function InviteToBoardModal(props: Props) {
  const { isOpen, onClose, onDone, workspaceSlug, defaultProjectId } = props;
  const [emails, setEmails] = useState("");
  const [kind, setKind] = useState<TInviteKind>("customer");
  const [picked, setPicked] = useState<string[]>(defaultProjectId ? [defaultProjectId] : []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [results, setResults] = useState<TBoardInviteResult[] | null>(null);
  const { joinedProjectIds, getProjectById } = useProject();
  const { allowPermissions } = useUserPermissions();

  // Only the boards this person may invite to: workspace admins any board, board admins their own
  const boards = useMemo(() => {
    const isWorkspaceAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);
    return joinedProjectIds
      .filter(
        (id) =>
          isWorkspaceAdmin ||
          allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT, workspaceSlug, id)
      )
      .map((id) => getProjectById(id))
      .filter((p): p is NonNullable<typeof p> => !!p);
  }, [joinedProjectIds, getProjectById, allowPermissions, workspaceSlug]);

  const list = splitEmails(emails);
  const reset = () => {
    setEmails("");
    setError("");
    setResults(null);
    setPicked(defaultProjectId ? [defaultProjectId] : []);
  };
  const close = () => {
    onClose();
    setTimeout(reset, 300);
  };

  const submit = async () => {
    setError("");
    if (list.length === 0) return setError("Enter at least one e-mail address.");
    if (picked.length === 0) return setError("Choose at least one board.");
    setBusy(true);
    try {
      const res = await accessService.inviteToBoards(workspaceSlug, { emails: list, kind, project_ids: picked });
      setResults(res.results);
      onDone?.();
      setToast({ type: "success", title: "Success!", message: "Invitations created." });
    } catch (e) {
      setError((e as { error?: string })?.error ?? "Could not send the invitation.");
    } finally {
      setBusy(false);
    }
  };

  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && close()}>
      <DialogContent size="md">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>Invite to board</DialogTitle>
              <DialogDescription>
                Invite by e-mail to one or more boards in one step. They get access when they accept.
              </DialogDescription>
            </DialogHeading>
          </DialogHeader>
          <DialogBody>
            {results ? (
              <div className="flex flex-col gap-3 text-body-xs-regular">
                {results.map((r) => (
                  <div key={r.email} className="flex flex-col gap-1">
                    <div className="text-body-xs-medium">
                      {r.email}{" "}
                      <span className="text-tertiary">
                        {r.status === "added"
                          ? `added to ${r.boards.join(", ")}`
                          : r.status === "already"
                            ? "is already on these boards"
                            : `invited to ${r.boards.join(", ")}`}
                      </span>
                    </div>
                    {r.invite_link && (
                      <input
                        readOnly
                        className="w-full rounded-md border border-subtle bg-surface-2 px-2 py-1 text-tertiary"
                        value={window.location.origin + r.invite_link}
                        onFocus={(e) => e.currentTarget.select()}
                        aria-label={`Invitation link for ${r.email}`}
                      />
                    )}
                  </div>
                ))}
                <div className="text-tertiary">
                  The e-mail is sent when mail is configured; otherwise copy the link above and send it yourself.
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-4 text-body-xs-regular">
                <label className="flex flex-col gap-1">
                  <span className="text-body-xs-medium">E-mail addresses</span>
                  <textarea
                    className="min-h-16 w-full resize-y rounded-md border border-subtle bg-surface-1 px-3 py-2 outline-none focus:border-strong"
                    placeholder="name@company.com, other@company.com"
                    value={emails}
                    onChange={(e) => setEmails(e.target.value)}
                  />
                </label>
                <div className="flex flex-col gap-1">
                  <span className="text-body-xs-medium">Who are they</span>
                  {KINDS.map((k) => (
                    <label key={k.key} className="flex cursor-pointer items-start gap-2">
                      <input type="radio" name="invite-kind" checked={kind === k.key} onChange={() => setKind(k.key)} />
                      <span>
                        <span className="text-body-xs-medium">{k.title}</span>{" "}
                        <span className="text-tertiary">{k.text}</span>
                      </span>
                    </label>
                  ))}
                </div>
                <div className="flex flex-col gap-1">
                  <span className="text-body-xs-medium">Boards</span>
                  <div className="flex max-h-44 flex-col gap-1 overflow-y-auto">
                    {boards.map((p) => (
                      <label key={p.id} className="flex cursor-pointer items-center gap-2">
                        <input type="checkbox" checked={picked.includes(p.id)} onChange={() => toggle(p.id)} />
                        <span className="text-tertiary">{p.identifier}</span>
                        <span>{p.name}</span>
                      </label>
                    ))}
                  </div>
                </div>
                {error && <div className="text-danger-primary">{error}</div>}
              </div>
            )}
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <div className="flex w-full items-center justify-end gap-2">
            <Button variant="secondary" size="md" stretch="auto" label={results ? "Close" : "Cancel"} onClick={close} />
            {!results && (
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                label={busy ? "Inviting..." : "Invite"}
                loading={busy}
                onClick={submit}
              />
            )}
          </div>
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
});
