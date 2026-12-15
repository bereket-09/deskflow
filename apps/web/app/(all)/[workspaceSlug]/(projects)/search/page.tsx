/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { IssueNavigator } from "@/components/jql/issue-navigator";

export default function SearchRoute() {
  return (
    <>
      <PageHead title="Issue Search" />
      <IssueNavigator />
    </>
  );
}
