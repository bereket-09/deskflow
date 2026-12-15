/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { MonthlySlaReport } from "@/components/support/reports/monthly-report-page";

export default function SupportReportsPage() {
  return (
    <>
      <PageHead title="Monthly SLA report" />
      <div className="relative h-full w-full overflow-y-auto">
        <MonthlySlaReport />
      </div>
    </>
  );
}
