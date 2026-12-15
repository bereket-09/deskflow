/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { HandoverReport } from "@/components/support/reports/handover-page";

export default function SupportHandoverPage() {
  return (
    <>
      <PageHead title="Shift handover" />
      <div className="relative h-full w-full overflow-y-auto">
        <HandoverReport />
      </div>
    </>
  );
}
