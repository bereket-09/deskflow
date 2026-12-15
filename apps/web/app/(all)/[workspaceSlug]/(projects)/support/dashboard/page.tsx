/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { SupportDashboard } from "@/components/support/reports/dashboard-page";

export default function SupportDashboardPage() {
  return (
    <>
      <PageHead title="Support dashboard" />
      <div className="relative h-full w-full overflow-y-auto">
        <SupportDashboard />
      </div>
    </>
  );
}
