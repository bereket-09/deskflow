/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { TeamPage } from "@/components/support/team/team-page";

export default function SupportTeamPageRoute() {
  return (
    <>
      <PageHead title="Team and shifts" />
      <div className="relative h-full w-full overflow-y-auto">
        <TeamPage />
      </div>
    </>
  );
}
