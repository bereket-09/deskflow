# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""JQL parse and compile errors with source positions."""


class JqlError(Exception):
    """Raised when a JQL query is syntactically invalid or references unknown fields/values."""

    def __init__(self, message: str, position: int = 0):
        super().__init__(message)
        self.message = message
        self.position = max(0, int(position))

    def to_dict(self):
        return {"detail": self.message, "position": self.position}
