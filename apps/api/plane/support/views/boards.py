# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A customer organisation can own several boards (projects)."""

from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Project
from plane.support.models import Customer, CustomerBoard
from plane.support.services.board_access import sync_board
from plane.support.views.base import ADMIN, SupportTeamView


def boards_payload(customer):
    return [
        {"id": str(b.project_id), "name": b.project.name, "identifier": b.project.identifier}
        for b in customer.boards.select_related("project").order_by("project__name")
    ]


class CustomerBoardsView(SupportTeamView):
    """GET lists the boards of a customer; POST {project} adds one; DELETE ?project= removes one."""

    write_role = ADMIN

    def _customer(self, pk):
        return Customer.objects.filter(workspace=self.workspace, pk=pk).first()

    def get(self, request, slug, pk):
        customer = self._customer(pk)
        return Response(boards_payload(customer)) if customer else Response(status=status.HTTP_404_NOT_FOUND)

    def post(self, request, slug, pk):
        customer = self._customer(pk)
        if customer is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        project = Project.objects.filter(workspace=self.workspace, pk=request.data.get("project")).first()
        if project is None:
            return Response({"project": ["Not found"]}, status=status.HTTP_400_BAD_REQUEST)
        CustomerBoard.objects.get_or_create(customer=customer, project=project)
        sync_board(project)
        return Response(boards_payload(customer), status=status.HTTP_201_CREATED)

    def delete(self, request, slug, pk):
        customer = self._customer(pk)
        if customer is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        for row in CustomerBoard.objects.filter(customer=customer, project_id=request.query_params.get("project")):
            row.delete()
            sync_board(row.project)
        return Response(boards_payload(customer))
