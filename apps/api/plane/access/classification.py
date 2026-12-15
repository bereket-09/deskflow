# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Tell staff from customers using the Jira history, and give customers Guest access to their own board.

Evidence comes from `tools/jira-import/people_evidence.py` (who did what on which Jira board). The rules are
deliberately cautious: only clear cases are changed; the rest are listed for a person to decide.

Staff when any of: a staff e-mail domain, logged work (customers do not log time), three or more actions on an
internal board (SUP, DEVOPS, ...). Customer when Jira says the account type is "customer", or the person only ever
appears on customer boards (CTM, TAL, ...) with at least five actions. Everything else is "unsure".
"""

import json
import os
from collections import Counter
from dataclasses import dataclass, field

from django.utils import timezone

from plane.db.models import IssueComment, Project, ProjectMember, User, Workspace, WorkspaceMember

PLACEHOLDER_DOMAIN = "jira-import.invalid"
# Your company's e-mail domains, comma separated (for example "example.com,example.org").
STAFF_DOMAINS = tuple(
    d.strip().lower() for d in os.environ.get("STAFF_EMAIL_DOMAINS", "").split(",") if d.strip()
)
INTERNAL_BOARDS = ("SUP", "DEVOPS", "PLAT", "TE")
CUSTOMER_BOARDS = ("CTM", "TAL")
GUEST, MEMBER = 5, 15
MIN_INTERNAL_ACTIONS = 3
MIN_CUSTOMER_ACTIONS = 5


def placeholder_email(account_id):
    """The e-mail the Jira importer gave this account: '712020:<uuid>' -> '020-<uuid>@jira-import.invalid'."""
    if ":" in account_id:
        prefix, rest = account_id.split(":", 1)
        return f"{prefix[-3:]}-{rest}@{PLACEHOLDER_DOMAIN}"
    return f"{account_id}@{PLACEHOLDER_DOMAIN}"


@dataclass
class Verdict:
    account_id: str
    name: str
    role: str  # staff | customer | unsure
    confident: bool
    evidence: str
    boards: list = field(default_factory=list)  # customer boards the person acts on
    user: object = None


def classify(account_id, info, internal=INTERNAL_BOARDS, staff_domains=STAFF_DOMAINS):
    names = info.get("names") or []
    name = names[0] if names else account_id
    boards = {b: sum(c.values()) for b, c in (info.get("boards") or {}).items()}
    internal_n = sum(n for b, n in boards.items() if b in internal)
    customer_boards = sorted(b for b in boards if b not in internal)
    customer_n = sum(n for b, n in boards.items() if b not in internal)
    emails = [e.lower() for e in info.get("emails") or []]
    worklogs = sum(c.get("worklog", 0) for c in (info.get("boards") or {}).values())
    summary = ", ".join(f"{b} {n}" for b, n in sorted(boards.items())) or "no activity"

    if "customer" in (info.get("types") or []):
        return Verdict(account_id, name, "customer", True, f"Jira account type is customer; {summary}", customer_boards)
    domain = next((e.split("@")[1] for e in emails if e.split("@")[1] in staff_domains), None)
    if domain:
        return Verdict(account_id, name, "staff", True, f"e-mail at {domain}; {summary}")
    if worklogs:
        return Verdict(account_id, name, "staff", True, f"logged work {worklogs}x (customers do not); {summary}")
    if internal_n >= MIN_INTERNAL_ACTIONS:
        return Verdict(account_id, name, "staff", True, f"{internal_n} actions on internal boards; {summary}")
    if name.lower() == "former user":
        return Verdict(
            account_id, name, "unsure", False, f"deleted Jira account, cannot tell; {summary}", customer_boards
        )
    if internal_n == 0 and customer_n >= MIN_CUSTOMER_ACTIONS:
        return Verdict(
            account_id,
            name,
            "customer",
            True,
            f"only on customer boards, no staff e-mail, no logged work; {summary}",
            customer_boards,
        )
    return Verdict(account_id, name, "unsure", False, f"too little activity to tell; {summary}", customer_boards)


def classify_all(evidence, **kw):
    verdicts = []
    users = {u.email.lower(): u for u in User.objects.filter(email__iendswith="@" + PLACEHOLDER_DOMAIN)}
    for account_id, info in evidence.items():
        v = classify(account_id, info, **kw)
        v.user = users.get(placeholder_email(account_id).lower())
        verdicts.append(v)
    return verdicts


def render_report(verdicts, applied=False):
    def rows(kind, confident):
        out = [v for v in verdicts if v.role == kind and v.confident == confident]
        return sorted(out, key=lambda v: v.name.lower())

    lines = [
        "# Access classification",
        "",
        f"Generated {timezone.now():%Y-%m-%d %H:%M}. " + ("Applied." if applied else "Dry run (nothing changed)."),
        "",
    ]
    counts = Counter((v.role, v.confident) for v in verdicts)
    lines.append(
        f"Staff (confident): {counts[('staff', True)]}. Customers (confident): {counts[('customer', True)]}. "
        f"Unsure, left as they are: {counts[('unsure', False)]}."
    )
    lines.append("")
    for title, kind, confident in (
        ("Customers (will become workspace Guests on their own board)", "customer", True),
        ("Unsure (please decide, nothing is changed for these)", "unsure", False),
        ("Staff (stay Members)", "staff", True),
    ):
        lines += [f"## {title}", "", "| Name | Boards | Evidence | In database |", "|---|---|---|---|"]
        for v in rows(kind, confident):
            lines.append(
                f"| {v.name} | {', '.join(v.boards) or '-'} | {v.evidence} | {'yes' if v.user else 'not imported'} |"
            )
        lines.append("")
    return "\n".join(lines)


def backup(workspace, users):
    wm = list(
        WorkspaceMember.all_objects.filter(workspace=workspace, member__in=users).values(
            "id", "role", "is_active", "deleted_at"
        )
    )
    pm = list(
        ProjectMember.all_objects.filter(workspace=workspace, member__in=users).values(
            "id", "role", "is_active", "deleted_at", "project_id", "member_id"
        )
    )
    flags = list(Project.objects.filter(workspace=workspace).values("id", "guest_view_all_features"))
    comments = list(IssueComment.objects.filter(workspace=workspace, actor__in=users).values("id", "access"))
    return json.dumps(
        {"workspace_members": wm, "project_members": pm, "projects": flags, "comments": comments}, default=str
    )


def mark_cross_customer(workspace, verdicts):
    """Someone acting on boards of two different customers is left for a person to decide.

    A board's customer comes from its CustomerBoard link; a board with no link counts as its own customer, so
    two unlinked boards are never opened to one person either.
    """
    from plane.support.services.board_access import owners_by_identifier

    owners = owners_by_identifier(workspace)
    for v in verdicts:
        if v.role != "customer" or not v.confident:
            continue
        customers = {owners.get(b, f"board:{b}") for b in v.boards}
        if len(customers) > 1:
            v.role, v.confident = "unsure", False
            v.evidence += f"; acts on boards of several customers ({', '.join(v.boards)}), decide by hand"
    return verdicts


def apply(workspace, verdicts, customer_boards=CUSTOMER_BOARDS):
    """Make the confident customers Guests on their own board(s) only. Returns what changed."""
    changed = Counter()
    mark_cross_customer(workspace, verdicts)
    customers = [v for v in verdicts if v.role == "customer" and v.confident and v.user is not None]
    projects = {p.identifier: p for p in Project.objects.filter(workspace=workspace)}
    for v in customers:
        own = [projects[b] for b in v.boards if b in projects]
        wm = WorkspaceMember.objects.filter(workspace=workspace, member=v.user).first()
        if wm is not None and wm.role != GUEST:
            wm.role = GUEST
            wm.save()
            changed["workspace role -> Guest"] += 1
        own_ids = {p.id for p in own}
        for pm in ProjectMember.objects.filter(workspace=workspace, member=v.user, is_active=True):
            if pm.project_id in own_ids:
                if pm.role != GUEST:
                    pm.role = GUEST
                    pm.save()
                    changed["board role -> Guest"] += 1
            else:
                pm.is_active = False
                pm.save()
                changed["left other boards"] += 1
        for p in own:
            if not ProjectMember.objects.filter(project=p, member=v.user, is_active=True).exists():
                row = ProjectMember.all_objects.filter(project=p, member=v.user).first()
                if row is None:
                    ProjectMember.objects.create(project=p, member=v.user, role=GUEST, workspace=workspace)
                else:
                    row.deleted_at, row.is_active, row.role = None, True, GUEST
                    row.save()
                changed["joined own board"] += 1
        # What a customer wrote is theirs to see: public
        n = IssueComment.objects.filter(workspace=workspace, actor=v.user, access="INTERNAL").update(access="EXTERNAL")
        changed["own comments made visible"] += n
    boards = {b for v in customers for b in v.boards} | set(customer_boards)
    n = Project.objects.filter(workspace=workspace, identifier__in=boards, guest_view_all_features=False).update(
        guest_view_all_features=True
    )
    changed["boards showing every ticket to guests"] += n
    return changed


def restore(workspace, payload):
    data = json.loads(payload)
    for row in data["workspace_members"]:
        WorkspaceMember.all_objects.filter(id=row["id"]).update(
            role=row["role"], is_active=row["is_active"], deleted_at=row["deleted_at"]
        )
    for row in data["project_members"]:
        ProjectMember.all_objects.filter(id=row["id"]).update(
            role=row["role"], is_active=row["is_active"], deleted_at=row["deleted_at"]
        )
    for row in data["projects"]:
        Project.objects.filter(id=row["id"]).update(guest_view_all_features=row["guest_view_all_features"])
    for row in data["comments"]:
        IssueComment.objects.filter(id=row["id"]).update(access=row["access"])
