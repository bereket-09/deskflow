# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

import pytest
from django.core.management import call_command

from plane.access import classification as c
from plane.db.models import IssueComment, ProjectMember, User, WorkspaceMember

from .conftest import add_comment

pytestmark = pytest.mark.django_db


def person(name, boards, emails=(), types=("atlassian",)):
    return {"names": [name], "emails": list(emails), "types": list(types), "boards": boards}


class TestRules:
    def test_rules(self):
        cases = {
            "customer only on customer boards": (person("A", {"CTM": {"comment": 8}}), "customer", True),
            "staff by e-mail": (person("B", {"CTM": {"comment": 8}}, ["b@staff.example"]), "staff", True),
            "staff because they log work": (person("C", {"TAL": {"worklog": 1, "comment": 9}}), "staff", True),
            "staff on internal board": (person("D", {"TAL": {"comment": 9}, "SUP": {"comment": 3}}), "staff", True),
            "jira customer type": (person("E", {"CTM": {"reporter": 1}}, types=["customer"]), "customer", True),
            "too little activity": (person("F", {"CTM": {"comment": 2}}), "unsure", False),
            "deleted account": (person("Former user", {"TAL": {"comment": 30}}), "unsure", False),
            "one stray action on internal board": (
                person("G", {"CTM": {"comment": 30}, "SUP": {"comment": 1}}),
                "unsure",
                False,
            ),
        }
        for label, (info, role, confident) in cases.items():
            v = c.classify("x", info, staff_domains=("staff.example",))
            assert (v.role, v.confident) == (role, confident), label

    def test_placeholder_email(self):
        assert c.placeholder_email("712020:abc") == "020-abc@jira-import.invalid"
        assert c.placeholder_email("557058:abc") == "058-abc@jira-import.invalid"
        assert c.placeholder_email("5a8b25") == "5a8b25@jira-import.invalid"


class TestApply:
    def test_customer_becomes_guest_on_own_board_only_and_can_be_undone(self, world, tmp_path):
        ws = world["ws"]
        user = User.objects.create(email="020-abc@jira-import.invalid", username="020abc")
        WorkspaceMember.objects.create(workspace=ws, member=user, role=15)
        for ident in ("CTM", "TAL", "SUP"):
            ProjectMember.objects.create(project=world["boards"][ident], member=user, role=15, workspace=ws)
        add_comment(world, "CTM", user, "INTERNAL", "mine")
        for p in world["boards"].values():
            p.guest_view_all_features = False
            p.save()
        evidence = {
            "712020:abc": person("Cust", {"CTM": {"comment": 9}}),
            "712020:def": person("Dev", {"SUP": {"comment": 9}}),
        }
        ev, backup = tmp_path / "ev.json", tmp_path / "undo.json"
        ev.write_text(json.dumps(evidence))
        call_command("classify_people", evidence=str(ev), report=str(tmp_path / "r.md"))  # dry run changes nothing
        assert WorkspaceMember.objects.get(member=user).role == 15
        call_command("classify_people", evidence=str(ev), apply=True, backup=str(backup), report=str(tmp_path / "r.md"))
        assert WorkspaceMember.objects.get(member=user).role == 5
        active = ProjectMember.objects.filter(member=user, is_active=True)
        assert [(p.project.identifier, p.role) for p in active] == [("CTM", 5)]
        assert IssueComment.objects.get(actor=user).access == "EXTERNAL"
        assert world["boards"]["CTM"].__class__.objects.get(identifier="CTM").guest_view_all_features
        assert "Cust" in (tmp_path / "r.md").read_text()
        # staff untouched
        assert WorkspaceMember.objects.get(member=world["staff"]).role == 15
        call_command("classify_people", restore=str(backup))
        assert WorkspaceMember.objects.get(member=user).role == 15
        assert ProjectMember.objects.filter(member=user, is_active=True).count() == 3
        assert IssueComment.objects.get(actor=user).access == "INTERNAL"
        assert not world["boards"]["CTM"].__class__.objects.get(identifier="CTM").guest_view_all_features

    def test_apply_needs_backup(self, world, tmp_path):
        from django.core.management.base import CommandError

        ev = tmp_path / "ev.json"
        ev.write_text("{}")
        with pytest.raises(CommandError):
            call_command("classify_people", evidence=str(ev), apply=True)


class TestManyCustomers:
    """With 20+ customers, someone active on two customers' boards must not be opened to both."""

    def _user(self, ws, suffix):
        user = User.objects.create(email=f"020-{suffix}@jira-import.invalid", username=f"020{suffix}")
        WorkspaceMember.objects.create(workspace=ws, member=user, role=15)
        return user

    def _run(self, world, tmp_path, evidence):
        ev, backup, report = tmp_path / "ev.json", tmp_path / "undo.json", tmp_path / "r.md"
        ev.write_text(json.dumps(evidence))
        call_command("classify_people", evidence=str(ev), apply=True, backup=str(backup), report=str(report))
        return report.read_text()

    def test_person_on_two_customers_boards_is_left_for_review(self, world, tmp_path):
        ws = world["ws"]
        user = self._user(ws, "two")
        report = self._run(world, tmp_path, {"712020:two": person("Both", {"CTM": {"comment": 9}, "TAL": {"comment": 9}})})
        assert WorkspaceMember.objects.get(member=user).role == 15  # unchanged
        assert not ProjectMember.objects.filter(member=user, role=5).exists()
        assert "several customers" in report

    def test_customer_with_two_linked_boards_gets_both(self, world, tmp_path):
        from plane.db.models import Project
        from plane.support.models import Customer, CustomerBoard

        ws = world["ws"]
        dev = Project.objects.create(name="CTM dev", identifier="CTMDEV", workspace=ws, network=0)
        contoso = Customer.objects.create(workspace=ws, name="Contoso")
        for p in (world["boards"]["CTM"], dev):
            CustomerBoard.objects.create(customer=contoso, project=p)
        user = self._user(ws, "one")
        self._run(world, tmp_path, {"712020:one": person("One", {"CTM": {"comment": 5}, "CTMDEV": {"comment": 5}})})
        assert WorkspaceMember.objects.get(member=user).role == 5
        assert set(
            ProjectMember.objects.filter(member=user, is_active=True).values_list("project__identifier", flat=True)
        ) == {"CTM", "CTMDEV"}
