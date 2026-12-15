/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { StatusPageAdmin } from "@/components/status-page/status-page-admin";

export default function SupportStatusPageRoute() {
  return (
    <>
      <PageHead title="Status page" />
      <div className="relative h-full w-full overflow-y-auto">
        <StatusPageAdmin />
      </div>
    </>
  );
}
