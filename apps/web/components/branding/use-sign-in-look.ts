/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect } from "react";
import useSWR from "swr";
import { setBrandName } from "@plane/i18n";
import { brandingService, DEFAULT_STYLE } from "@/services/branding.service";
import type { TSignInLook } from "@/services/branding.service";
import { BRANDING_STYLE_ID, buildBrandCss, buildLookCss } from "./brand-css";
import { loadFont } from "./fonts";

export const SIGN_IN_LOOK_KEY = "SIGN_IN_LOOK";

/** The sign-in page's look (signed out); the defaults while loading or if the request fails. */
export const useSignInLook = (): TSignInLook => {
  const { data } = useSWR(SIGN_IN_LOOK_KEY, () => brandingService.signInLook(), {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  return data ?? DEFAULT_STYLE;
};

/** Puts the look's fonts, corners and button colour on the page while it is shown. */
export const useApplySignInLook = (look: TSignInLook) => {
  const { primary_color, dark_primary_color, font_body, font_heading, radius, product_name } = look;
  setBrandName(product_name);
  useEffect(() => {
    loadFont(font_body);
    loadFont(font_heading);
    let el = document.getElementById(BRANDING_STYLE_ID) as HTMLStyleElement | null;
    const own = !el;
    if (!el) {
      el = document.createElement("style");
      el.id = BRANDING_STYLE_ID;
      document.head.appendChild(el);
    }
    el.textContent = [
      buildBrandCss(primary_color, dark_primary_color),
      buildLookCss({
        font_body,
        font_heading,
        radius,
        density: "comfortable",
        sidebar: "standard",
        accent_scope: "buttons",
        primary_color,
        dark_primary_color,
      }),
    ].join("\n");
    return () => {
      if (own) el?.remove();
    };
  }, [primary_color, dark_primary_color, font_body, font_heading, radius]);
};
