/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { TimesheetPage } from "@/components/time-tracking/timesheet-page";

export default function TimesheetRoute() {
  return (
    <>
      <PageHead title="Timesheet" />
      <TimesheetPage />
    </>
  );
}
