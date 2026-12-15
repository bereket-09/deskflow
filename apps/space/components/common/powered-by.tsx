/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

type TPoweredBy = {
  disabled?: boolean;
};

/** The "Powered by Plane" footer is removed in this fork; kept as a no-op so callers need no change. */
export function PoweredBy(_props: TPoweredBy) {
  return null;
}
