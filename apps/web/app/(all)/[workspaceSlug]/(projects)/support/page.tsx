/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { SupportQueue } from "@/components/support/queue/queue-page";

export default function SupportQueuePage() {
  return (
    <>
      <PageHead title="Support queue" />
      <div className="relative h-full w-full overflow-y-auto">
        <SupportQueue />
      </div>
    </>
  );
}
