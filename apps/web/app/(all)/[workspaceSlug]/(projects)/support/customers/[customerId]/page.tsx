/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { PageHead } from "@/components/core/page-title";
import { CustomerDetail } from "@/components/support/customers/customer-detail";

export default function SupportCustomerDetailPage() {
  return (
    <>
      <PageHead title="Customer" />
      <div className="relative h-full w-full overflow-y-auto">
        <CustomerDetail />
      </div>
    </>
  );
}
