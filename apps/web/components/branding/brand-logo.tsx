/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { cn } from "@plane/utils";

type Props = {
  logoUrl: string;
  alt: string;
  className?: string;
  /** Shown when no logo is set or it fails to load */
  children: ReactNode;
};

/** The workspace's brand logo, or its children (the stock workspace avatar) when none is set. */
export function BrandLogo({ logoUrl, alt, className, children }: Props) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [logoUrl]);

  if (!logoUrl || failed) return <>{children}</>;
  return (
    <img
      src={logoUrl}
      alt={alt}
      onError={() => setFailed(true)}
      className={cn("shrink-0 rounded-sm object-contain", className)}
    />
  );
}
