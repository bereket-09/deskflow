# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""GitHub / GitLab connections (one per org or repo webhook) and the branch, commit and PR links they create."""

# Python imports
import base64
import hashlib
import secrets

# Django imports
from django.conf import settings
from django.db import models

# Third party imports
from cryptography.fernet import Fernet, InvalidToken

# Module imports
from plane.db.models.base import BaseModel
from plane.db.models.project import ProjectBaseModel

GITHUB = "github"
GITLAB = "gitlab"
PROVIDERS = (GITHUB, GITLAB)

BRANCH, COMMIT, PULL_REQUEST = "branch", "commit", "pull_request"
KINDS = (BRANCH, COMMIT, PULL_REQUEST)

PR_OPEN, PR_MERGED, PR_CLOSED, PR_DRAFT = "open", "merged", "closed", "draft"
PR_STATES = (PR_OPEN, PR_MERGED, PR_CLOSED, PR_DRAFT)


def _fernet():
    digest = hashlib.sha256(f"vcs:{settings.SECRET_KEY}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(secret):
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def generate_secret():
    return secrets.token_urlsafe(32)


class VcsConnection(BaseModel):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="vcs_connections")
    provider = models.CharField(max_length=10)
    name = models.CharField(max_length=100)
    # Self-hosted GitLab / GitHub Enterprise address; informational, no request is ever made to it
    base_url = models.CharField(max_length=300, blank=True, default="")
    # Fernet token of the webhook secret: the signature check needs the plain value, the API never returns it
    # again after creation (or rotation).
    secret_encrypted = models.TextField()
    # Smart action: move linked items to the project's first "completed" state when a PR / MR merges
    move_on_merge = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    last_delivery_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=20, blank=True, default="")
    last_event = models.CharField(max_length=50, blank=True, default="")
    last_error = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "vcs_connections"
        ordering = ("created_at",)
        indexes = [models.Index(fields=["workspace", "provider"], name="vcs_conn_ws_provider_idx")]

    @property
    def secret(self):
        return decrypt_secret(self.secret_encrypted)

    @secret.setter
    def secret(self, value):
        self.secret_encrypted = encrypt_secret(value)

    def __str__(self):
        return f"{self.provider}:{self.name}"


class VcsLink(ProjectBaseModel):
    """One branch, commit or pull request mentioning a work item. `ref` is the branch name, the commit sha or the
    PR / MR number, so a redelivery updates the row instead of adding one."""

    connection = models.ForeignKey(VcsConnection, on_delete=models.CASCADE, related_name="links")
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="vcs_links")
    kind = models.CharField(max_length=20)
    repo = models.CharField(max_length=255, blank=True, default="")
    ref = models.CharField(max_length=255)
    title = models.CharField(max_length=255, blank=True, default="")
    author = models.CharField(max_length=255, blank=True, default="")
    # pull requests: open | merged | closed | draft
    state = models.CharField(max_length=20, blank=True, default="")
    url = models.CharField(max_length=500, blank=True, default="")
    occurred_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "vcs_links"
        ordering = ("-occurred_at", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "issue", "kind", "repo", "ref"],
                condition=models.Q(deleted_at__isnull=True),
                name="vcs_link_unique",
            ),
        ]
        indexes = [models.Index(fields=["issue", "kind"], name="vcs_link_issue_kind_idx")]
