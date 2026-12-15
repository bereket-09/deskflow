# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Store email and portal attachments as ordinary Plane work-item attachments."""

# Python imports
import io
import logging
import uuid

# Django imports
from django.conf import settings

# Module imports
from plane.db.models import FileAsset
from plane.settings.storage import S3Storage
from plane.utils.path_validator import sanitize_filename

logger = logging.getLogger("plane.support")

MAX_ATTACHMENTS_PER_MESSAGE = 20


def store_attachment(*, ticket, filename, content_type, data: bytes, comment=None, user=None):
    """Upload bytes to object storage and register them on the ticket. Returns the FileAsset or None."""
    if not data:
        return None
    if len(data) > settings.FILE_SIZE_LIMIT:
        logger.info("Skipping attachment %s on ticket %s: over size limit", filename, ticket.id)
        return None
    issue = ticket.issue
    name = sanitize_filename(filename or "") or f"attachment-{uuid.uuid4().hex[:8]}"
    key = f"{issue.workspace_id}/{uuid.uuid4().hex}-{name}"
    content_type = content_type or "application/octet-stream"
    if not S3Storage().upload_file(io.BytesIO(data), key, content_type=content_type):
        return None
    # Files that came from the client are always visible to them; team uploads stay internal.
    attributes = {"name": name, "type": content_type, "size": len(data), "client_visible": True}
    if comment is not None:
        attributes["comment_id"] = str(comment.id)
    return FileAsset.objects.create(
        attributes=attributes,
        asset=key,
        size=len(data),
        workspace_id=issue.workspace_id,
        project_id=issue.project_id,
        issue_id=issue.id,
        created_by=user,
        entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        is_uploaded=True,
        external_source="support_email" if comment is None or user is None else "support_portal",
    )


def save_email_attachments(msg, *, ticket, comment=None):
    saved = []
    for part in msg.iter_attachments():
        if len(saved) >= MAX_ATTACHMENTS_PER_MESSAGE:
            break
        try:
            data = part.get_content()
            if isinstance(data, str):
                data = data.encode()
            asset = store_attachment(
                ticket=ticket,
                filename=part.get_filename(),
                content_type=part.get_content_type(),
                data=data,
                comment=comment,
            )
            if asset:
                saved.append(asset)
        except Exception:  # one bad attachment must not lose the whole email
            logger.exception("Could not store an email attachment for ticket %s", ticket.id)
    return saved
