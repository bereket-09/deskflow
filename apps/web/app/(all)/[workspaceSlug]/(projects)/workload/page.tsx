/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { WorkloadPage } from "@/components/planning-views/workload-page";

export default function WorkloadRoute() {
  return (
    <>
      <PageHead title="Workload" />
      <WorkloadPage />
    </>
  );
}
