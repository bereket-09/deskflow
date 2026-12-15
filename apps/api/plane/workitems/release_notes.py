# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Release notes from the done items of a release.

Internal notes list every completed item with its key. Customer notes follow one rule: an item is shown only if it
is customer-facing (its project is a support desk / customer board, or it has a support ticket) and it carries no
label named "internal". Customer notes never print work item keys.
"""

from plane.db.models import Issue
from plane.workitems.models import IssueRelease

SECTIONS = (("features", "Features"), ("fixes", "Bug fixes"), ("other", "Other"))
BUG_WORDS = ("bug", "defect", "incident", "fix", "problem")
FEATURE_WORDS = ("feature", "story", "improvement", "enhancement", "epic")


def section_for(type_name):
    name = (type_name or "").lower()
    if any(w in name for w in BUG_WORDS):
        return "fixes"
    if any(w in name for w in FEATURE_WORDS):
        return "features"
    return "other"


def is_customer_facing(issue, desk_projects):
    labels = {link.label.name.strip().lower() for link in issue.label_issue.all()}
    if "internal" in labels:
        return False
    return issue.project_id in desk_projects or hasattr(issue, "support_ticket")


def build_release_notes(version, audience="internal"):
    from plane.support.models import SupportDesk

    ids = IssueRelease.objects.filter(version=version, kind=IssueRelease.FIX).values_list("issue_id", flat=True)
    issues = list(
        Issue.issue_objects.filter(id__in=ids, state__group="completed")
        .select_related("project", "type", "state")
        .prefetch_related("label_issue__label")
        .order_by("project__identifier", "sequence_id")
    )
    customer = audience == "customer"
    if customer:
        desk_projects = set(
            SupportDesk.objects.filter(project__workspace_id=version.workspace_id, is_enabled=True).values_list(
                "project_id", flat=True
            )
        )
        issues = [i for i in issues if is_customer_facing(i, desk_projects)]
    grouped = {key: [] for key, _ in SECTIONS}
    for issue in issues:
        item = {"title": issue.name, "type": issue.type.name if issue.type else ""}
        if not customer:
            item["key"] = f"{issue.project.identifier}-{issue.sequence_id}"
        grouped[section_for(item["type"])].append(item)
    sections = [{"key": k, "title": t, "items": grouped[k]} for k, t in SECTIONS if grouped[k]]
    lines = [f"# {version.name}"]
    if version.release_date:
        lines[0] += f" ({version.release_date.isoformat()})"
    for section in sections:
        lines += ["", f"## {section['title']}"]
        lines += [f"- {i['key'] + ': ' if 'key' in i else ''}{i['title']}" for i in section["items"]]
    return {
        "audience": audience,
        "sections": sections,
        "count": len(issues),
        "markdown": "\n".join(lines) + "\n",
    }
