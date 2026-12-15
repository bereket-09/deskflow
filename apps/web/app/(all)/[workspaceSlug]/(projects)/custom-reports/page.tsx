/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { CustomReportsPage } from "@/components/custom-reports/custom-reports-page";

export default function CustomReportsRoute() {
  return (
    <>
      <PageHead title="Custom reports" />
      <CustomReportsPage />
    </>
  );
}
