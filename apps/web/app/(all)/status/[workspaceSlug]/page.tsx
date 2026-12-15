/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useParams } from "react-router";
import { PublicStatusPage } from "@/components/status-page/public-status-page";

export const meta = () => [{ title: "Status" }, { name: "robots", content: "noindex" }];

export default function PublicStatusRoute() {
  const { workspaceSlug } = useParams();
  return (
    <div className="h-full w-full overflow-y-auto bg-surface-1">
      <PublicStatusPage slug={workspaceSlug ?? ""} />
    </div>
  );
}
