/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";

import { useTranslation } from "@plane/i18n";
import { DeleteOutline, DownloadOutline, MoreHorizontalOutline } from "@makeplane/propel/icons";
import { Tooltip } from "@makeplane/propel/components/tooltip";
import type { TIssueServiceType } from "@plane/types";
import { EIssueServiceType } from "@plane/types";
// ui
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { convertBytesToSize, getFileExtension, getFileURL, renderFormattedDate } from "@plane/utils";
// components
//
import { getFileIcon } from "@/components/icons";
// helpers
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useMember } from "@/hooks/store/use-member";
import { usePlatformOS } from "@/hooks/use-platform-os";
import { previewKind, previewURL } from "./attachment-viewer";

type TIssueAttachmentsListItem = {
  attachmentId: string;
  disabled?: boolean;
  issueServiceType?: TIssueServiceType;
  /** Opens the attachment viewer; without it the file opens in a new tab */
  onOpen?: (attachmentId: string) => void;
};

export const IssueAttachmentsListItem = observer(function IssueAttachmentsListItem(props: TIssueAttachmentsListItem) {
  const { t } = useTranslation();
  // props
  const { attachmentId, disabled, issueServiceType = EIssueServiceType.ISSUES, onOpen } = props;
  // store hooks
  const { getUserDetails } = useMember();
  const {
    attachment: { getAttachmentById },
    toggleDeleteAttachmentModal,
  } = useIssueDetail(issueServiceType);
  // derived values
  const attachment = attachmentId ? getAttachmentById(attachmentId) : undefined;
  const fileName = attachment?.attributes.name ?? "";
  const fileExtension = getFileExtension(fileName);
  const fileURL = getFileURL(attachment?.asset_url ?? "");
  // hooks
  const { isMobile } = usePlatformOS();

  if (!attachment) return <></>;

  const kind = previewKind((attachment.attributes as { type?: string }).type, fileExtension);
  const uploader = attachment.created_by ? getUserDetails(attachment.created_by)?.display_name : undefined;
  const open = () => (onOpen ? onOpen(attachmentId) : window.open(previewURL(fileURL ?? ""), "_blank"));

  // Jira-style card: thumbnail (image preview or file icon), name, date; download and menu on hover
  return (
    <div
      role="presentation"
      className="group relative w-40 shrink-0 overflow-hidden rounded-md border border-subtle bg-surface-1 hover:border-strong"
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}
    >
      <button
        type="button"
        onClick={open}
        className="block w-full text-left outline-none focus-visible:ring-2 focus-visible:ring-accent-strong"
        aria-label={`Open ${fileName}`}
      >
        <div className="grid h-24 place-items-center overflow-hidden bg-layer-1">
          {kind === "image" ? (
            <img
              src={previewURL(fileURL ?? "")}
              alt=""
              loading="lazy"
              className="h-full w-full object-cover object-top"
            />
          ) : (
            <span className="scale-150">{getFileIcon(fileExtension, 22)}</span>
          )}
        </div>
        <div className="px-2 py-1.5">
          <Tooltip label={fileName} layout="stacked" disabled={isMobile}>
            <p className="truncate text-caption-md-medium text-primary">{fileName}</p>
          </Tooltip>
          <p className="truncate text-caption-sm-regular text-tertiary">
            {renderFormattedDate(attachment.updated_at)} · {convertBytesToSize(attachment.attributes.size)}
          </p>
        </div>
      </button>

      <div className="shadow-sm absolute top-1 right-1 flex items-center gap-0.5 rounded-md bg-surface-1/90 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100">
        <a
          href={fileURL}
          download={fileName}
          className="grid size-6 place-items-center rounded text-secondary hover:bg-layer-1"
          aria-label={`Download ${fileName}`}
          title={uploader ? `Download · uploaded by ${uploader}` : "Download"}
        >
          <DownloadOutline className="size-3.5" />
        </a>
        <Menu>
          <MenuTrigger
            render={
              <IconButton
                variant="ghost"
                size="sm"
                disabled={disabled}
                aria-label={t("aria_labels.common.more_actions")}
                icon={<Icon icon={MoreHorizontalOutline} />}
              />
            }
          />
          <MenuContent side="bottom" align="end">
            <MenuItem
              icon={<Icon icon={DeleteOutline} />}
              label={t("common.actions.delete")}
              onClick={() => {
                toggleDeleteAttachmentModal(attachmentId);
              }}
            />
          </MenuContent>
        </Menu>
      </div>
    </div>
  );
});
