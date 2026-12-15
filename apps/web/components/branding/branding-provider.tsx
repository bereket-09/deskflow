/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useLayoutEffect } from "react";
import type { ReactNode } from "react";
import { setBrandName } from "@plane/i18n";
import { BRANDING_STYLE_ID, buildBrandCss, buildLookCss } from "./brand-css";
import { loadFont } from "./fonts";
import { useBranding } from "./use-branding";

const FAVICON_ATTR = "data-workspace-branding";
const ICON_SELECTOR = 'link[rel~="icon"]';

type Props = { children: ReactNode };

/**
 * Applies the workspace's branding: the accent colour tokens, the favicon and the browser tab title suffix.
 * Renders its children untouched; with no saved branding it applies the Deskflow defaults.
 */
export function BrandingProvider({ children }: Props) {
  const { branding } = useBranding();
  const { primary_color, dark_primary_color, favicon_url, product_name } = branding;
  const { font_body, font_heading, radius, density, sidebar, accent_scope } = branding;
  // translated strings say "Plane"; swap in the configured product name
  setBrandName(product_name);

  // Colours: one <style> element, updated in place so a change repaints without a reload
  useLayoutEffect(() => {
    let el = document.getElementById(BRANDING_STYLE_ID) as HTMLStyleElement | null;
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
        density,
        sidebar,
        accent_scope,
        primary_color,
        dark_primary_color,
      }),
    ].join("\n");
  }, [primary_color, dark_primary_color, font_body, font_heading, radius, density, sidebar, accent_scope]);

  // Fonts load only when a look uses them; the sidebar style is read from <html> by the stylesheet
  useEffect(() => {
    loadFont(font_body);
    loadFont(font_heading);
  }, [font_body, font_heading]);
  useEffect(() => {
    const html = document.documentElement;
    if (sidebar && sidebar !== "standard") html.setAttribute("data-brand-sidebar", sidebar);
    else html.removeAttribute("data-brand-sidebar");
    return () => html.removeAttribute("data-brand-sidebar");
  }, [sidebar]);

  useEffect(() => () => document.getElementById(BRANDING_STYLE_ID)?.remove(), []);

  // Favicon: hide the stock icons and add ours, or restore them when none is set
  useEffect(() => {
    const own = document.querySelectorAll(`link[${FAVICON_ATTR}]`);
    own.forEach((n) => n.remove());
    const stock = Array.from(document.querySelectorAll<HTMLLinkElement>(`${ICON_SELECTOR}:not([${FAVICON_ATTR}])`));
    if (!favicon_url) {
      stock.forEach((n) => (n.disabled = false));
      return;
    }
    stock.forEach((n) => (n.disabled = true));
    const link = document.createElement("link");
    link.rel = "icon";
    link.href = favicon_url;
    link.setAttribute(FAVICON_ATTR, "true");
    document.head.appendChild(link);
    return () => {
      link.remove();
      stock.forEach((n) => (n.disabled = false));
    };
  }, [favicon_url]);

  // Title: keep "<page> | <product name>" whichever page sets document.title
  useEffect(() => {
    if (!product_name) return;
    const suffix = ` | ${product_name}`;
    const apply = () => {
      const current = document.title;
      if (!current || current.endsWith(suffix) || current === product_name) return;
      document.title = `${current}${suffix}`;
    };
    apply();
    const titleEl = document.querySelector("title");
    if (!titleEl) return;
    const observer = new MutationObserver(apply);
    observer.observe(titleEl, {
      childList: true,
      characterData: true,
      subtree: true,
    });
    return () => {
      observer.disconnect();
      if (document.title.endsWith(suffix)) document.title = document.title.slice(0, -suffix.length);
    };
  }, [product_name]);

  return <>{children}</>;
}
