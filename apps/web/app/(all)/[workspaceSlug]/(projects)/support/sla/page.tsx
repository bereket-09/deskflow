/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { SlaSettings } from "@/components/support/sla/sla-settings";

export default function SupportSlaPage() {
  return (
    <>
      <PageHead title="SLA policies" />
      <div className="relative h-full w-full overflow-y-auto">
        <SlaSettings />
      </div>
    </>
  );
}
