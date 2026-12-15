/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { TextArea, errorText } from "@/components/support/ui";
import type { TRelease } from "@/services/workitems-admin.service";
import { workitemsAdminService } from "@/services/workitems-admin.service";

type Audience = "internal" | "customer";

/**
 * Release notes for one release: drafted from its done items (grouped Features / Bug fixes / Other), editable,
 * saved on the release, copyable as Markdown. "Customer" drops internal-only work and work item keys.
 */
export function ReleaseNotesPanel(props: {
  release: TRelease;
  workspaceSlug: string;
  projectId: string;
  canAdmin: boolean;
  onSaved: () => void;
}) {
  const { release, workspaceSlug, projectId, canAdmin } = props;
  const [audience, setAudience] = useState<Audience>("internal");
  const [text, setText] = useState(release.release_notes);
  const [busy, setBusy] = useState(false);
  const dirty = text !== release.release_notes;

  useEffect(() => setText(release.release_notes), [release.release_notes]);

  const generate = async (next: Audience = audience) => {
    setBusy(true);
    try {
      const notes = await workitemsAdminService.getReleaseNotes(workspaceSlug, projectId, release.id, next);
      setText(notes.markdown);
      if (notes.count === 0) setToast({ type: "info", title: "No finished items to list yet", message: release.name });
    } catch (err) {
      setToast({ type: "error", title: "Could not build the notes", message: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    try {
      await workitemsAdminService.updateVersion(workspaceSlug, projectId, release.id, { release_notes: text });
      props.onSaved();
      setToast({ type: "success", title: "Release notes saved", message: release.name });
    } catch (err) {
      setToast({ type: "error", title: "Could not save", message: errorText(err) });
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setToast({ type: "success", title: "Copied as Markdown", message: release.name });
    } catch {
      setToast({ type: "error", title: "Could not copy", message: "Select the text and copy it by hand." });
    }
  };

  return (
    <div className="mt-3 flex flex-col gap-2 pl-1">
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-1" role="group" aria-label="Audience">
          {(["internal", "customer"] as const).map((a) => (
            <button
              key={a}
              type="button"
              aria-pressed={audience === a}
              onClick={() => {
                setAudience(a);
                void generate(a);
              }}
              className={cn(
                "rounded-md px-2 py-1 text-12 font-medium",
                audience === a ? "bg-layer-2 text-primary" : "text-tertiary hover:text-primary"
              )}
            >
              {a === "internal" ? "Internal" : "Customer-facing"}
            </button>
          ))}
        </div>
        <span className="text-12 text-tertiary">
          {audience === "customer"
            ? "Hides items labelled internal and items not on a customer board; no item keys."
            : "Every finished item, with its key."}
        </span>
      </div>
      <TextArea
        aria-label="Release notes"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Generate the notes from the finished items, then edit them here."
        className="font-mono min-h-48 text-12"
        readOnly={!canAdmin}
      />
      <div className="flex items-center gap-2">
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          label="Copy Markdown"
          disabled={!text}
          onClick={() => void copy()}
        />
        {canAdmin && (
          <>
            <Button
              variant="secondary"
              size="md"
              stretch="auto"
              label={busy ? "Generating" : text ? "Regenerate" : "Generate"}
              disabled={busy}
              onClick={() => void generate()}
            />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label="Save notes"
              disabled={!dirty}
              onClick={() => void save()}
            />
          </>
        )}
        {text && dirty && <span className="text-12 text-tertiary">Unsaved changes</span>}
      </div>
    </div>
  );
}
