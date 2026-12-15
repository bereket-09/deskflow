/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { observer } from "mobx-react";
import {
  ChevronLeftOutline,
  ChevronRightOutline,
  CloseOutline,
  DownloadOutline,
  NewTabOutline,
} from "@makeplane/propel/icons";
import type { TIssueServiceType } from "@plane/types";
import { EIssueServiceType } from "@plane/types";
import { cn, convertBytesToSize, getFileExtension, getFileURL, renderFormattedDate } from "@plane/utils";
import { getFileIcon } from "@/components/icons";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useMember } from "@/hooks/store/use-member";

type TKind = "image" | "pdf" | "text" | "video" | "none";

const IMAGE = new Set(["png", "jpg", "jpeg", "gif", "webp"]);
const TEXT = new Set(["txt", "log", "csv"]);

/** What the viewer can show. Matches the server's inline allow-list; anything else is offered as a download. */
export function previewKind(mime: string | undefined, extension: string): TKind {
  const type = (mime ?? "").toLowerCase();
  const ext = extension.toLowerCase();
  if (type === "image/svg+xml" || ext === "svg") return "none";
  if (type.startsWith("image/") || IMAGE.has(ext)) return "image";
  if (type === "application/pdf" || ext === "pdf") return "pdf";
  if (type === "text/plain" || type === "text/csv" || TEXT.has(ext)) return "text";
  if (type === "video/mp4" || ext === "mp4") return "video";
  return "none";
}

/** The URL that shows the file in the browser instead of downloading it. */
export function previewURL(downloadURL: string) {
  return `${downloadURL}${downloadURL.includes("?") ? "&" : "?"}preview=1`;
}

type Props = {
  attachmentIds: string[];
  currentId: string;
  onChange: (id: string) => void;
  onClose: () => void;
  issueServiceType?: TIssueServiceType;
};

/** Full-screen attachment viewer, like Jira's: images, PDFs, text and video in place, arrows between files. */
export const AttachmentViewer = observer(function AttachmentViewer(props: Props) {
  const { attachmentIds, currentId, onChange, onClose, issueServiceType = EIssueServiceType.ISSUES } = props;
  const {
    attachment: { getAttachmentById },
  } = useIssueDetail(issueServiceType);
  const { getUserDetails } = useMember();
  const closeRef = useRef<HTMLButtonElement>(null);
  const [zoomed, setZoomed] = useState(false);
  const [failed, setFailed] = useState(false);

  const index = attachmentIds.indexOf(currentId);
  const attachment = getAttachmentById(currentId);
  const go = (step: number) => {
    if (attachmentIds.length < 2) return;
    const next = attachmentIds[(index + step + attachmentIds.length) % attachmentIds.length];
    onChange(next);
  };

  useEffect(() => {
    setZoomed(false);
    setFailed(false);
  }, [currentId]);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      } else if (e.key === "ArrowRight") go(1);
      else if (e.key === "ArrowLeft") go(-1);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  if (!attachment) return null;

  const name = attachment.attributes.name ?? "";
  const extension = getFileExtension(name);
  const kind = failed ? "none" : previewKind((attachment.attributes as { type?: string }).type, extension);
  const downloadURL = getFileURL(attachment.asset_url ?? "") ?? "";
  const viewURL = previewURL(downloadURL);
  const uploader = attachment.created_by ? getUserDetails(attachment.created_by)?.display_name : undefined;

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Attachment ${name}`}
      className="fixed inset-0 z-[60] flex flex-col bg-black/90 text-white"
    >
      <header className="flex h-14 shrink-0 items-center gap-3 px-4">
        <span className="shrink-0">{getFileIcon(extension, 20)}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-14 font-medium">{name}</p>
          <p className="truncate text-12 text-white/60">
            {convertBytesToSize(attachment.attributes.size)}
            {uploader ? ` · ${uploader}` : ""}
            {attachment.updated_at ? ` · ${renderFormattedDate(attachment.updated_at)}` : ""}
          </p>
        </div>
        {attachmentIds.length > 1 && (
          <span className="text-12 text-white/60 tabular-nums">
            {index + 1} of {attachmentIds.length}
          </span>
        )}
        {kind !== "none" && (
          <a
            href={viewURL}
            target="_blank"
            rel="noopener noreferrer"
            className="grid size-9 place-items-center rounded-md hover:bg-white/10"
            aria-label="Open in new tab"
            title="Open in new tab"
          >
            <NewTabOutline className="size-4" />
          </a>
        )}
        <a
          href={downloadURL}
          download={name}
          className="grid size-9 place-items-center rounded-md hover:bg-white/10"
          aria-label="Download"
          title="Download"
        >
          <DownloadOutline className="size-4" />
        </a>
        <button
          ref={closeRef}
          type="button"
          onClick={onClose}
          className="grid size-9 place-items-center rounded-md hover:bg-white/10"
          aria-label="Close"
          title="Close (Esc)"
        >
          <CloseOutline className="size-4" />
        </button>
      </header>

      {/* oxlint-disable-next-line jsx_a11y/click-events-have-key-events, jsx_a11y/no-static-element-interactions -- backdrop click-to-close; Esc already closes the viewer from the keyboard */}
      <div
        className="relative flex min-h-0 flex-1 items-center justify-center px-16 pb-6"
        onClick={(e) => e.target === e.currentTarget && onClose()}
      >
        {attachmentIds.length > 1 && (
          <>
            <NavButton side="left" onClick={() => go(-1)} />
            <NavButton side="right" onClick={() => go(1)} />
          </>
        )}

        {kind === "image" && (
          <div className={cn("max-h-full max-w-full", zoomed ? "overflow-auto" : "flex items-center justify-center")}>
            {/* oxlint-disable-next-line jsx_a11y/click-events-have-key-events -- pointer-only zoom toggle on an image; the content stays viewable without it */}
            <img
              key={currentId}
              src={viewURL}
              alt={name}
              onError={() => setFailed(true)}
              onClick={() => setZoomed((z) => !z)}
              className={cn(
                "shadow-2xl rounded",
                zoomed
                  ? "max-w-none cursor-zoom-out"
                  : "max-h-[calc(100vh-7rem)] max-w-full cursor-zoom-in object-contain"
              )}
            />
          </div>
        )}

        {(kind === "pdf" || kind === "text") && (
          // oxlint-disable-next-line react/iframe-missing-sandbox -- sandboxing breaks the browser's built-in PDF/text viewer; the source is our own same-origin attachment URL
          <iframe key={currentId} src={viewURL} title={name} className="h-full w-full max-w-5xl rounded bg-white" />
        )}

        {kind === "video" && (
          // eslint-disable-next-line jsx-a11y/media-has-caption -- user uploads have no caption track
          <video key={currentId} src={viewURL} controls className="max-h-full max-w-full rounded" />
        )}

        {kind === "none" && (
          <div className="flex flex-col items-center gap-4 rounded-xl bg-white/5 px-10 py-12 text-center">
            <span className="scale-[2.5]">{getFileIcon(extension, 28)}</span>
            <p className="mt-4 text-16 font-medium">{name}</p>
            <p className="text-13 text-white/60">
              {failed ? "This file could not be shown here." : "There is no preview for this type of file."}
            </p>
            <a
              href={downloadURL}
              download={name}
              className="flex items-center gap-2 rounded-md bg-white px-4 py-2 text-13 font-medium text-black hover:bg-white/90"
            >
              <DownloadOutline className="size-4" /> Download
            </a>
          </div>
        )}
      </div>
    </div>,
    document.body
  );
});

function NavButton({ side, onClick }: { side: "left" | "right"; onClick: () => void }) {
  const Icon = side === "left" ? ChevronLeftOutline : ChevronRightOutline;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={side === "left" ? "Previous attachment" : "Next attachment"}
      className={cn(
        "absolute top-1/2 z-10 grid size-11 -translate-y-1/2 place-items-center rounded-full bg-white/10 hover:bg-white/20",
        side === "left" ? "left-3" : "right-3"
      )}
    >
      <Icon className="size-5" />
    </button>
  );
}
