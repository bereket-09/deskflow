/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TFontKey } from "@/services/branding.service";

type TFont = { label: string; family: string; kind: "sans" | "serif"; google?: string };

const SANS_FALLBACK = 'ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif';
const SERIF_FALLBACK = 'ui-serif, Georgia, "Times New Roman", serif';

/**
 * Fonts a look can use. Inter ships with the app; "system" uses the device's own font; the others load from
 * Google Fonts only when a look picks them.
 */
export const FONTS: Record<TFontKey, TFont> = {
  inter: { label: "Inter", family: `"Inter Variable", ${SANS_FALLBACK}`, kind: "sans" },
  system: { label: "System font", family: SANS_FALLBACK, kind: "sans" },
  manrope: { label: "Manrope", family: `"Manrope", ${SANS_FALLBACK}`, kind: "sans", google: "Manrope:wght@300..800" },
  "plus-jakarta-sans": {
    label: "Plus Jakarta Sans",
    family: `"Plus Jakarta Sans", ${SANS_FALLBACK}`,
    kind: "sans",
    google: "Plus+Jakarta+Sans:wght@300..800",
  },
  "dm-sans": { label: "DM Sans", family: `"DM Sans", ${SANS_FALLBACK}`, kind: "sans", google: "DM+Sans:wght@300..800" },
  "ibm-plex-sans": {
    label: "IBM Plex Sans",
    family: `"IBM Plex Sans", ${SANS_FALLBACK}`,
    kind: "sans",
    google: "IBM+Plex+Sans:wght@300;400;500;600;700",
  },
  outfit: { label: "Outfit", family: `"Outfit", ${SANS_FALLBACK}`, kind: "sans", google: "Outfit:wght@300..800" },
  "space-grotesk": {
    label: "Space Grotesk",
    family: `"Space Grotesk", ${SANS_FALLBACK}`,
    kind: "sans",
    google: "Space+Grotesk:wght@300..700",
  },
  geist: { label: "Geist", family: `"Geist", ${SANS_FALLBACK}`, kind: "sans", google: "Geist:wght@300..800" },
  "source-serif-4": {
    label: "Source Serif",
    family: `"Source Serif 4", ${SERIF_FALLBACK}`,
    kind: "serif",
    google: "Source+Serif+4:opsz,wght@8..60,300..700",
  },
  fraunces: {
    label: "Fraunces",
    family: `"Fraunces", ${SERIF_FALLBACK}`,
    kind: "serif",
    google: "Fraunces:opsz,wght@9..144,300..800",
  },
};

export const FONT_KEYS = Object.keys(FONTS) as TFontKey[];

export const fontFamily = (key: TFontKey | undefined) => (FONTS[key ?? "inter"] ?? FONTS.inter).family;

/** Adds the stylesheet for a Google font once; Inter and the system font need nothing. */
export const loadFont = (key: TFontKey | undefined) => {
  const font = key ? FONTS[key] : undefined;
  if (!font?.google || typeof document === "undefined") return;
  const id = `brand-font-${key}`;
  if (document.getElementById(id)) return;
  const link = document.createElement("link");
  link.id = id;
  link.rel = "stylesheet";
  link.href = `https://fonts.googleapis.com/css2?family=${font.google}&display=swap`;
  document.head.appendChild(link);
};
