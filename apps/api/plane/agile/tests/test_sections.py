# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.agile.models import ListSectionItem
from plane.agile.tests.conftest import client_for, url


def names(rows):
    return [r["name"] for r in rows]


@pytest.mark.django_db
class TestListSections:
    def make(self, w, name):
        res = client_for(w["alice"]).post(url(w, "sections/"), {"name": name}, format="json")
        assert res.status_code == 201, res.data
        return res.data["id"]

    def test_create_move_order_and_unsectioned(self, world):
        w = world
        a, b, c = w["issue"]("A"), w["issue"]("B"), w["issue"]("C")
        s1, s2 = self.make(w, "Waiting on customer"), self.make(w, "Priority")
        cl = client_for(w["alice"])
        assert cl.post(url(w, "sections/move/"), {"issue_ids": [str(a.id), str(b.id)], "to": s1}, format="json").status_code == 200
        res = cl.get(url(w, "sections/"))
        assert [s["name"] for s in res.data["sections"]] == ["Waiting on customer", "Priority"]
        assert names(res.data["sections"][0]["items"]) == ["A", "B"]
        assert names(res.data["unsectioned"]) == ["C"]
        # drag B above A, then C into the other section, then A across sections
        cl.post(url(w, "sections/move/"), {"issue_ids": [str(b.id)], "to": s1, "before_id": str(a.id)}, format="json")
        cl.post(url(w, "sections/move/"), {"issue_ids": [str(a.id)], "to": s2}, format="json")
        res = cl.get(url(w, "sections/"))
        assert names(res.data["sections"][0]["items"]) == ["B"]
        assert names(res.data["sections"][1]["items"]) == ["A"]
        assert ListSectionItem.objects.filter(issue=a).count() == 1
        # back out
        cl.post(url(w, "sections/move/"), {"issue_ids": [str(a.id)], "to": "none"}, format="json")
        assert sorted(names(cl.get(url(w, "sections/")).data["unsectioned"])) == ["A", "C"]

    def test_reorder_rename_delete_sections(self, world):
        w = world
        a = w["issue"]("A")
        s1, s2, s3 = (self.make(w, n) for n in ("One", "Two", "Three"))
        cl = client_for(w["alice"])
        assert cl.patch(url(w, f"sections/{s3}/"), {"before_id": s1, "name": "Three!"}, format="json").status_code == 200
        res = cl.get(url(w, "sections/"))
        assert [s["name"] for s in res.data["sections"]] == ["Three!", "One", "Two"]
        cl.post(url(w, "sections/move/"), {"issue_ids": [str(a.id)], "to": s2}, format="json")
        assert cl.delete(url(w, f"sections/{s2}/")).status_code == 204
        res = cl.get(url(w, "sections/"))
        assert len(res.data["sections"]) == 2 and names(res.data["unsectioned"]) == ["A"]
        # an item can go into a section again after its old placement was removed
        cl.post(url(w, "sections/move/"), {"issue_ids": [str(a.id)], "to": s1}, format="json")
        assert names(cl.get(url(w, "sections/")).data["sections"][1]["items"]) == ["A"]

    def test_validation_and_permissions(self, world):
        w = world
        a = w["issue"]("A")
        assert client_for(w["guest"]).get(url(w, "sections/")).status_code == 404
        assert client_for(w["outsider"]).post(url(w, "sections/"), {"name": "x"}, format="json").status_code == 404
        cl = client_for(w["alice"])
        assert cl.post(url(w, "sections/"), {"name": "  "}, format="json").status_code == 400
        assert cl.post(url(w, "sections/move/"), {"issue_ids": [str(a.id)], "to": "nope"}, format="json").status_code == 400
