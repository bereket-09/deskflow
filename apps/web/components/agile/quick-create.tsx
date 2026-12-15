/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { setToast } from "@plane/blocks/toast";
import { agileService } from "@/services/agile.service";
import { IssueService } from "@/services/issue/issue.service";
import { BACKLOG_ID, errorText } from "./utils";

const issueService = new IssueService();

type Props = {
  workspaceSlug: string;
  projectId: string;
  sectionId: string;
  onCreated: () => void | Promise<unknown>;
};

/** Inline "+ Create work item" row: type a title and press Enter, the form stays open for the next one. */
export function QuickCreate({ workspaceSlug, projectId, sectionId, onCreated }: Props) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  const create = async () => {
    const title = name.trim();
    if (!title || busy) return;
    setBusy(true);
    try {
      const issue = await issueService.createIssue(workspaceSlug, projectId, {
        name: title,
        project_id: projectId,
      });
      await agileService.move(workspaceSlug, projectId, {
        issue_ids: [issue.id],
        to: sectionId,
      });
      setName("");
      await onCreated();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't create the work item",
        message: errorText(err, "Please try again."),
      });
    } finally {
      setBusy(false);
      inputRef.current?.focus();
    }
  };

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex h-8 w-full items-center gap-1.5 px-3 text-body-sm-regular text-tertiary hover:bg-layer-1 hover:text-secondary"
      >
        <span className="text-body-md-medium">+</span> Create work item
      </button>
    );
  }
  return (
    <div className="flex items-center gap-2 border-t border-subtle bg-layer-1 px-3 py-1.5">
      <input
        ref={inputRef}
        value={name}
        disabled={busy}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") void create();
          if (e.key === "Escape") {
            setName("");
            setOpen(false);
          }
        }}
        onBlur={() => !name.trim() && setOpen(false)}
        placeholder={sectionId === BACKLOG_ID ? "What needs to be done? (Backlog)" : "What needs to be done?"}
        className="h-7 min-w-0 flex-1 rounded-md border border-accent-strong bg-surface-1 px-2 text-body-sm-regular text-primary outline-none"
      />
      <span className="shrink-0 text-caption-sm-regular text-tertiary">Enter to create, Esc to cancel</span>
    </div>
  );
}
