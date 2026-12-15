# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira people as local placeholder users (no password, no real email), shared by the Jira import commands."""

import json
import re

from django.db import IntegrityError, transaction

from plane.db.models import Profile, User, WorkspaceMember

PLACEHOLDER_DOMAIN = "jira-import.invalid"


def placeholder_email(account_id):
    slug = re.sub(r"[^a-z0-9]+", "-", account_id.lower()).strip("-")[-40:]
    return slug, f"{slug}@{PLACEHOLDER_DOMAIN}"


class PlaceholderUsers:
    """Maps a Jira person ({"accountId", "displayName"}) to a placeholder User, creating it when missing."""

    def __init__(self, workspace, cache=None):
        self.ws = workspace
        self.cache = {} if cache is None else cache  # jira accountId -> User

    def for_person(self, person):
        if not person or not person.get("accountId"):
            return None
        account = person["accountId"]
        if account in self.cache:
            return self.cache[account]
        slug, email = placeholder_email(account)
        name = (person.get("displayName") or "Jira user").strip()
        first, _, last = name.partition(" ")
        user = User.objects.filter(email=email).first()
        if user is not None and not user.is_active:
            user = merged_into(user) or user  # a duplicate account that was merged into one person
        if user is None:
            user = legacy_twin(name, slug)
        if user is None:
            user = User(
                email=email,
                username=f"jira-{slug}"[:128],
                first_name=first[:255],
                last_name=last[:255],
                display_name=name[:255],
                is_password_autoset=True,
                is_active=True,
            )
            user.set_unusable_password()
            user.save()
            Profile.objects.get_or_create(user=user, defaults={"is_onboarded": True})
        WorkspaceMember.objects.get_or_create(workspace=self.ws, member=user, defaults={"role": 15})
        self.cache[account] = user
        return user


LEGACY_PREFIX = "020-"


def _is_legacy(user):
    return user.email.split("@")[0].startswith(LEGACY_PREFIX)


def legacy_twin(name, slug):
    """Atlassian migrated some people to a second account ("020-..." ids). If a normal placeholder with the
    same name already exists, the legacy account is that person (no second user)."""
    if not slug.startswith(LEGACY_PREFIX):
        return None
    twins = [
        u
        for u in User.objects.filter(
            email__endswith=f"@{PLACEHOLDER_DOMAIN}", display_name__iexact=name, is_active=True
        )
        if not _is_legacy(u)
    ]
    return twins[0] if len(twins) == 1 else None


def merged_into(user):
    """The person a merged (inactive) duplicate placeholder was folded into, or None."""
    twins = [
        u
        for u in User.objects.filter(
            email__endswith=f"@{PLACEHOLDER_DOMAIN}", display_name__iexact=user.display_name, is_active=True
        )
        if not _is_legacy(u)
    ]
    return twins[0] if len(twins) == 1 else None


def duplicate_groups():
    """[(canonical, [legacy duplicates])] for placeholder people that exist twice: same name (any case), one normal
    account and legacy "020-" ones. Groups with several normal accounts or only legacy ones are left alone."""
    groups = {}
    for user in User.objects.filter(email__endswith=f"@{PLACEHOLDER_DOMAIN}", is_active=True):
        groups.setdefault((user.display_name or "").strip().lower(), []).append(user)
    found = []
    for name, users in groups.items():
        if len(users) < 2 or name in ("", "former user", "jira user"):
            continue
        normal = [u for u in users if not _is_legacy(u)]
        legacy = [u for u in users if _is_legacy(u)]
        if len(normal) == 1 and legacy:
            found.append((normal[0], legacy))
    return found


def _repoint(dup, canonical, backup):
    """Point every row that references `dup` at `canonical`; rows that would break a unique rule are removed."""
    changed = 0
    for rel in User._meta.related_objects:
        if not (rel.many_to_one or rel.one_to_many) or rel.related_model is User:
            continue
        model, field = rel.related_model, rel.field.name
        manager = model._base_manager
        pks = list(manager.filter(**{field: dup}).values_list("pk", flat=True))
        if not pks:
            continue
        for pk in pks:
            try:
                with transaction.atomic():
                    manager.filter(pk=pk).update(**{field: canonical})
                backup.append({"model": model._meta.label, "pk": str(pk), "field": field, "old": str(dup.pk)})
            except IntegrityError:
                with transaction.atomic():
                    manager.filter(pk=pk).delete()
                backup.append(
                    {"model": model._meta.label, "pk": str(pk), "field": field, "old": str(dup.pk), "deleted": True}
                )
            changed += 1
    return changed


def merge_duplicates(dry_run=False, backup_path=None):
    """Fold legacy duplicate placeholder users into their normal account. Returns a list of report dicts."""
    from plane.db.models import IssueComment, Issue

    report, backup = [], []
    for canonical, dups in duplicate_groups():
        for dup in dups:
            entry = {"name": canonical.display_name, "keep": canonical.email, "merge": dup.email}
            if dry_run:
                entry["rows"] = sum(
                    rel.related_model._base_manager.filter(**{rel.field.name: dup}).count()
                    for rel in User._meta.related_objects
                    if (rel.many_to_one or rel.one_to_many) and rel.related_model is not User
                )
                report.append(entry)
                continue
            with transaction.atomic():
                entry["rows"] = _repoint(dup, canonical, backup)
                # @mention chips in descriptions and comments carry the user id
                for model, column in ((IssueComment, "comment_html"), (Issue, "description_html")):
                    for row in model._base_manager.filter(**{f"{column}__contains": str(dup.pk)}):
                        backup.append(
                            {
                                "model": model._meta.label,
                                "pk": str(row.pk),
                                "field": column,
                                "html": getattr(row, column),
                            }
                        )
                        model._base_manager.filter(pk=row.pk).update(
                            **{column: getattr(row, column).replace(str(dup.pk), str(canonical.pk))}
                        )
                        entry["rows"] += 1
                User.objects.filter(pk=dup.pk).update(is_active=False, username=f"merged-{dup.pk}"[:128])
            report.append(entry)
    if backup_path and backup:
        with open(backup_path, "w") as fh:
            json.dump(backup, fh)
    return report
