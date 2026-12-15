/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { KnowledgePage } from "@/components/support/kb/knowledge-page";

export default function SupportKnowledgePageRoute() {
  return (
    <>
      <PageHead title="Knowledge base" />
      <div className="relative h-full w-full overflow-y-auto">
        <KnowledgePage />
      </div>
    </>
  );
}
