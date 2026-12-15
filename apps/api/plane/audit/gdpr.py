# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""GDPR helpers: anonymise a user in place and export what we hold about them.

Anonymising keeps the user row (so every work item, comment and activity they authored stays attributed,
now to "Deleted user") and scrubs everything personal on it.
"""

from django.utils import timezone

from plane.db.models import Account, APIToken, Issue, IssueComment, Profile, Session, User, WorkspaceMember

DELETED_NAME = "Deleted user"


def anonymise_user(user):
    uid = user.pk.hex if hasattr(user.pk, "hex") else str(user.pk)
    user.email = f"deleted-{uid}@anonymised.invalid"
    user.username = f"deleted_{uid}"
    user.first_name = DELETED_NAME
    user.last_name = ""
    user.display_name = DELETED_NAME
    user.avatar = ""
    user.avatar_asset = None
    user.cover_image = None
    user.cover_image_asset = None
    user.mobile_number = None
    user.last_login_ip = ""
    user.last_login_uagent = ""
    user.is_active = False
    user.set_unusable_password()
    user.save()
    Account.objects.filter(user=user).delete()
    APIToken.objects.filter(user=user).delete()
    Session.objects.filter(user_id=str(user.pk)).delete()
    WorkspaceMember.objects.filter(member=user).update(is_active=False)
    Profile.objects.filter(user=user).update(company_name="", last_workspace_id=None)
    return user


def user_workspace_ids(user):
    return set(WorkspaceMember.objects.filter(member=user, is_active=True).values_list("workspace_id", flat=True))


def export_user_data(user):
    memberships = list(
        WorkspaceMember.objects.filter(member=user).values("workspace__slug", "role", "is_active", "created_at")
    )
    issues = [
        {"id": str(i["id"]), "name": i["name"], "project_id": str(i["project_id"]), "sequence_id": i["sequence_id"],
         "created_at": i["created_at"].isoformat()}
        for i in Issue.objects.filter(created_by=user).values("id", "name", "project_id", "sequence_id", "created_at")
    ]
    comments = [
        {"id": str(c["id"]), "issue_id": str(c["issue_id"]), "text": c["comment_stripped"],
         "created_at": c["created_at"].isoformat()}
        for c in IssueComment.objects.filter(actor=user).values("id", "issue_id", "comment_stripped", "created_at")
    ]
    tokens = list(APIToken.objects.filter(user=user).values("label", "description", "created_at", "last_used"))
    for t in tokens:
        t["created_at"] = t["created_at"].isoformat()
        t["last_used"] = t["last_used"].isoformat() if t["last_used"] else None
    for m in memberships:
        m["created_at"] = m["created_at"].isoformat()
    return {
        "exported_at": timezone.now().isoformat(),
        "user": {
            "id": str(user.pk), "email": user.email, "username": user.username, "first_name": user.first_name,
            "last_name": user.last_name, "display_name": user.display_name, "mobile_number": user.mobile_number,
            "date_joined": user.date_joined.isoformat() if user.date_joined else None,
            "last_login": user.last_login.isoformat() if user.last_login else None,
            "last_login_ip": getattr(user, "last_login_ip", ""),
        },
        "workspace_memberships": memberships,
        "login_providers": list(Account.objects.filter(user=user).values_list("provider", flat=True)),
        "work_items_created": issues,
        "comments": comments,
        "api_tokens": tokens,
    }
