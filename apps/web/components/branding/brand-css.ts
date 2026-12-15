/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { DEFAULT_PRIMARY_COLOR } from "@/services/branding.service";
import type { TDensity, TLookStyle, TRadius } from "@/services/branding.service";
import { fontFamily } from "./fonts";

export const BRANDING_STYLE_ID = "workspace-branding-theme";

const HEX = /^#[0-9a-f]{6}$/i;

export const isHexColor = (value: string | undefined | null): value is string => !!value && HEX.test(value);

/** Black or white, whichever reads better on top of the colour. */
export const readableOn = (hex: string): "#ffffff" | "#111111" => {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.4 ? "#111111" : "#ffffff";
};

/**
 * Builds the brand colour CSS from one hex. The brand colour goes on primary buttons only (Plane's filled
 * `bg-accent-primary text-inverse` buttons) and their hover / pressed shades. Plane's own accent scale stays
 * as it is, so links, progress bars, focus rings, selected states and status colours keep their usual
 * meaning instead of all turning the brand colour (red reads as "error" or "over budget").
 */
export const buildBrandCss = (primary: string, dark?: string): string => {
  const light = isHexColor(primary) ? primary : DEFAULT_PRIMARY_COLOR;
  const night = isHexColor(dark) ? dark : light;
  const vars = (base: string, hover: string, active: string) =>
    `--brand-button:${base};--brand-button-hover:${hover};--brand-button-active:${active};--brand-button-text:${readableOn(base)};`;
  const enabled = ':not(:disabled):not([aria-disabled="true"]):not([aria-busy="true"])';
  const button = `.bg-accent-primary.text-inverse${enabled}`;
  const rules = (root: string) =>
    [
      `${root} ${button}{background-color:var(--brand-button);color:var(--brand-button-text)}`,
      `${root} ${button}:hover{background-color:var(--brand-button-hover)}`,
      `${root} ${button}:active{background-color:var(--brand-button-active)}`,
    ].join("\n");
  const lightRoot = 'html[data-theme*="light"]';
  const darkRoot = 'html[data-theme*="dark"]';
  return [
    `${lightRoot}{${vars(light, `color-mix(in oklch, ${light}, black 18%)`, `color-mix(in oklch, ${light}, black 32%)`)}}`,
    `${darkRoot}{${vars(night, `color-mix(in oklch, ${night}, white 14%)`, `color-mix(in oklch, ${night}, white 30%)`)}}`,
    rules(lightRoot),
    rules(darkRoot),
  ].join("\n");
};

const RADII: Record<TRadius, Record<string, string> | null> = {
  sharp: { xs: "1px", sm: "2px", md: "3px", lg: "4px", xl: "6px", "2xl": "8px", "3xl": "10px" },
  soft: null, // the app's own corners
  round: { xs: "0.25rem", sm: "0.375rem", md: "0.5rem", lg: "0.75rem", xl: "1rem", "2xl": "1.25rem", "3xl": "1.5rem" },
};
// Tailwind's spacing unit; every padding, gap and fixed size is a multiple of it
const SPACING: Record<TDensity, string | null> = { compact: "0.225rem", comfortable: null, spacious: "0.275rem" };

const tint = (c: string, pct: number) =>
  [
    `--bg-surface-1:color-mix(in oklch, ${c} ${pct}%, var(--neutral-white));`,
    `--bg-surface-2:color-mix(in oklch, ${c} ${pct + 2}%, var(--neutral-100));`,
    `--bg-layer-1:color-mix(in oklch, ${c} ${pct + 4}%, var(--neutral-200));`,
    `--bg-layer-1-hover:color-mix(in oklch, ${c} ${pct + 6}%, var(--neutral-300));`,
    `--bg-layer-transparent-hover:color-mix(in oklch, ${c} 12%, transparent);`,
  ].join("");

const accent = (c: string, darkMode: boolean) => {
  const shade = darkMode ? "white" : "black";
  return [
    `--bg-accent-primary:${c};`,
    `--bg-accent-primary-hover:color-mix(in oklch, ${c}, ${shade} 15%);`,
    `--bg-accent-primary-active:color-mix(in oklch, ${c}, ${shade} 28%);`,
    `--bg-accent-subtle:color-mix(in oklch, ${c} 14%, var(--bg-surface-1));`,
    `--bg-accent-subtle-hover:color-mix(in oklch, ${c} 20%, var(--bg-surface-1));`,
    `--bg-accent-subtle-active:color-mix(in oklch, ${c} 26%, var(--bg-surface-1));`,
    `--border-accent-strong:${c};`,
    `--txt-accent-primary:color-mix(in oklch, ${c}, ${shade} ${darkMode ? 25 : 10}%);`,
  ].join("");
};

/**
 * The rest of a look as CSS: fonts, corner radius, density, the sidebar style and (optionally) the brand colour
 * on every accent instead of primary buttons only. Everything goes through the app's own tokens.
 */
export const buildLookCss = (
  look: Pick<
    TLookStyle,
    | "font_body"
    | "font_heading"
    | "radius"
    | "density"
    | "sidebar"
    | "accent_scope"
    | "primary_color"
    | "dark_primary_color"
  >
): string => {
  const root: string[] = [];
  if (look.font_body && look.font_body !== "inter") root.push(`--font-body:${fontFamily(look.font_body)};`);
  if (look.font_heading && look.font_heading !== "inter") root.push(`--font-heading:${fontFamily(look.font_heading)};`);
  const radii = RADII[look.radius] ?? null;
  if (radii) Object.entries(radii).forEach(([k, v]) => root.push(`--radius-${k}:${v};`));
  const spacing = SPACING[look.density] ?? null;
  if (spacing) root.push(`--spacing:${spacing};`);
  const css = [root.length ? `html{${root.join("")}}` : ""];
  if (look.font_heading && look.font_heading !== look.font_body) {
    css.push(`h1,h2,h3,h4,[class*="text-h"]{font-family:var(--font-heading)}`);
  }

  const light = isHexColor(look.primary_color) ? look.primary_color : DEFAULT_PRIMARY_COLOR;
  const night = isHexColor(look.dark_primary_color) ? look.dark_primary_color : light;
  if (look.sidebar === "tinted") {
    // a wash of the brand colour over the sidebar's usual surfaces, in light and dark mode
    css.push(`html[data-theme*="light"][data-brand-sidebar="tinted"] [data-app-sidebar]{${tint(light, 6)}}`);
    css.push(`html[data-theme*="dark"][data-brand-sidebar="tinted"] [data-app-sidebar]{${tint(night, 10)}}`);
  }
  if (look.accent_scope === "everywhere") {
    css.push(`html[data-theme*="light"]{${accent(light, false)}}`, `html[data-theme*="dark"]{${accent(night, true)}}`);
  }
  return css.filter(Boolean).join("\n");
};
