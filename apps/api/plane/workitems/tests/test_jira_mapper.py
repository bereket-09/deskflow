# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.workitems.jira import JiraFieldMapper
from plane.workitems.models import CustomFieldValue, IssueComponent, IssueRelease


@pytest.mark.django_db
def test_apply_links_versions_components_and_custom_fields(world):
    """Bulk-created links must carry the workspace (bulk_create skips save())."""
    project, issue = world["project"], world["issue"]
    mapper = JiraFieldMapper(
        project,
        {"versions": [{"id": "1", "name": "2.0"}], "components": [{"id": "9", "name": "API"}]},
        {"customfield_1": "Team area"},
        lambda person: None,
    )
    raw = {
        "fields": {
            "issuetype": {"name": "Epic"},
            "fixVersions": [{"id": "1", "name": "2.0"}],
            "components": [{"id": "9", "name": "API"}],
            "customfield_1": {"value": "Payments"},
        }
    }
    mapper.apply(issue, raw)
    for model in (IssueRelease, IssueComponent, CustomFieldValue):
        row = model.objects.get(issue=issue)
        assert row.workspace_id == project.workspace_id
