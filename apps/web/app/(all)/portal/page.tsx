/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { PortalPage } from "@/components/support/portal/portal-page";

export default function PortalRoute() {
  return (
    <>
      <PageHead title="Support portal" />
      <div className="h-full w-full overflow-y-auto">
        <PortalPage />
      </div>
    </>
  );
}
