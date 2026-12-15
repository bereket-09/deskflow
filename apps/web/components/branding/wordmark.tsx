/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { cn } from "@plane/utils";
import { DEFAULT_PRIMARY_COLOR, DEFAULT_PRODUCT_NAME } from "@/services/branding.service";
import { readableOn } from "./brand-css";

type Props = {
  className?: string;
  /** Only the square mark, no name */
  compact?: boolean;
  /** From the look; the Deskflow defaults when left out */
  name?: string;
  logo?: string;
  color?: string;
};

/** Fork: product wordmark used where Plane's logo was (sign-in, onboarding, invitations). */
export function Wordmark({ className, compact = false, name, logo, color }: Props) {
  const product = name || DEFAULT_PRODUCT_NAME;
  const brand = color || DEFAULT_PRIMARY_COLOR;
  return (
    <span className={cn("inline-flex items-center gap-2 text-primary", className)} aria-label={product}>
      {logo ? (
        <img src={logo} alt="" className="size-7 rounded-md object-contain" />
      ) : (
        <span
          className="grid size-7 place-items-center rounded-md text-14 font-semibold"
          style={{ background: brand, color: readableOn(brand) }}
          aria-hidden
        >
          {product.trim().charAt(0).toLowerCase() || "p"}
        </span>
      )}
      {!compact && <span className="text-16 font-semibold tracking-tight">{product}</span>}
    </span>
  );
}
