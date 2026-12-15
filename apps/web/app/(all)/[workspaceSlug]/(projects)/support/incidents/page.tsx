/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { IncidentsPage } from "@/components/support/incidents/incidents-page";

export default function SupportIncidentsPageRoute() {
  return (
    <>
      <PageHead title="Major incidents" />
      <div className="relative h-full w-full overflow-y-auto">
        <IncidentsPage />
      </div>
    </>
  );
}
