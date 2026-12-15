/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { SupportSettings } from "@/components/support/settings/support-settings";

export default function SupportSettingsPage() {
  return (
    <>
      <PageHead title="Support settings" />
      <div className="relative h-full w-full overflow-y-auto">
        <SupportSettings />
      </div>
    </>
  );
}
