# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Issue attachments download by default. With ?preview=1 the attachment viewer gets an inline URL,
but only for allow-listed types; anything else (HTML, SVG, Office files) still downloads."""

from unittest import mock

import pytest

from plane.db.models import FileAsset, Issue, Project, ProjectMember, State


@pytest.fixture
def attachment_factory(workspace, create_user):
    project = Project.objects.create(name="Apps", identifier="APP", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, workspace=workspace)
    State.objects.create(name="Open", group="unstarted", project=project, workspace=workspace, default=True)
    issue = Issue.objects.create(name="Bug", project=project, workspace=workspace)

    def make(name, mime):
        asset = FileAsset.objects.create(
            attributes={"name": name, "type": mime, "size": 10},
            asset=f"{workspace.id}/{name}",
            size=10,
            workspace=workspace,
            project=project,
            issue=issue,
            created_by=create_user,
            entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
            is_uploaded=True,
        )
        return f"/api/assets/v2/workspaces/{workspace.slug}/projects/{project.id}/issues/{issue.id}/attachments/{asset.id}/"

    return make


def _signed_params(session_client, url):
    with mock.patch("plane.settings.storage.boto3") as mock_boto3:
        s3_client = mock_boto3.client.return_value
        s3_client.generate_presigned_url.return_value = "https://signed.example/file"
        response = session_client.get(url)
    assert response.status_code == 302
    return s3_client.generate_presigned_url.call_args.kwargs["Params"]


@pytest.mark.contract
@pytest.mark.django_db
@pytest.mark.parametrize(
    "name, mime, expected_disposition, expected_type",
    [
        ("shot.png", "image/png", "inline", "image/png"),
        ("spec.pdf", "application/pdf", "inline", "application/pdf"),
        ("log.txt", "text/plain", "inline", "text/plain"),
        ("page.html", "text/html", "attachment", None),
        ("logo.svg", "image/svg+xml", "attachment", None),
        ("sheet.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "attachment", None),
    ],
)
def test_preview_is_inline_only_for_safe_types(
    session_client, attachment_factory, name, mime, expected_disposition, expected_type
):
    params = _signed_params(session_client, attachment_factory(name, mime) + "?preview=1")
    assert params["ResponseContentDisposition"].split(";")[0] == expected_disposition
    assert params.get("ResponseContentType") == expected_type


@pytest.mark.contract
@pytest.mark.django_db
def test_without_preview_attachments_download(session_client, attachment_factory):
    params = _signed_params(session_client, attachment_factory("shot.png", "image/png"))
    assert params["ResponseContentDisposition"].split(";")[0] == "attachment"
    assert "ResponseContentType" not in params
