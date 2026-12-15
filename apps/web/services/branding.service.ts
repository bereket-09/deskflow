/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TFontKey =
  | "inter"
  | "system"
  | "manrope"
  | "plus-jakarta-sans"
  | "dm-sans"
  | "ibm-plex-sans"
  | "outfit"
  | "space-grotesk"
  | "geist"
  | "source-serif-4"
  | "fraunces";
export type TRadius = "sharp" | "soft" | "round";
export type TDensity = "compact" | "comfortable" | "spacious";
export type TSidebarStyle = "standard" | "tinted" | "dark";
export type TSignInLayout = "split" | "centered" | "minimal";
export type TSignInBackground = "aurora" | "grid" | "solid" | "image";
export type TAccentScope = "buttons" | "everywhere";

/** Everything one look holds. */
export type TLookStyle = {
  product_name: string;
  logo_url: string;
  favicon_url: string;
  primary_color: string;
  dark_primary_color: string;
  login_tagline: string;
  accent_scope: TAccentScope;
  font_body: TFontKey;
  font_heading: TFontKey;
  radius: TRadius;
  density: TDensity;
  sidebar: TSidebarStyle;
  signin_layout: TSignInLayout;
  signin_background: TSignInBackground;
  signin_image_url: string;
  signin_headline: string;
};

/** The active look of a workspace (defaults filled in). */
export type TBranding = TLookStyle & {
  look_id?: string | null;
  look_name?: string;
  is_default?: boolean;
  default_product_name?: string;
  default_primary_color?: string;
};

export type TBrandLook = TLookStyle & { id: string; name: string; is_active: boolean };

/** What the sign-in page may know. */
export type TSignInLook = Pick<
  TLookStyle,
  | "product_name"
  | "logo_url"
  | "favicon_url"
  | "primary_color"
  | "dark_primary_color"
  | "login_tagline"
  | "font_body"
  | "font_heading"
  | "radius"
  | "signin_layout"
  | "signin_background"
  | "signin_image_url"
  | "signin_headline"
>;

export type TBrandingPayload = Partial<TLookStyle>;
export type TLookPayload = Partial<TLookStyle> & { name?: string; copy_from?: string };

export const DEFAULT_PRODUCT_NAME = "Deskflow";
export const DEFAULT_PRIMARY_COLOR = "#E30613";
export const MAX_LOOKS = 5;

export const DEFAULT_STYLE: TLookStyle = {
  product_name: DEFAULT_PRODUCT_NAME,
  logo_url: "",
  favicon_url: "",
  primary_color: DEFAULT_PRIMARY_COLOR,
  dark_primary_color: "",
  login_tagline: "",
  accent_scope: "buttons",
  font_body: "inter",
  font_heading: "inter",
  radius: "soft",
  density: "comfortable",
  sidebar: "standard",
  signin_layout: "split",
  signin_background: "aurora",
  signin_image_url: "",
  signin_headline: "",
};

export const DEFAULT_BRANDING: TBranding = { ...DEFAULT_STYLE, is_default: true };

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class BrandingService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  fetch(slug: string): Promise<TBranding> {
    return unwrap(this.get(`/api/branding/workspaces/${slug}/`));
  }

  update(slug: string, payload: TBrandingPayload): Promise<TBranding> {
    return unwrap(this.patch(`/api/branding/workspaces/${slug}/`, payload));
  }

  /** Back to the defaults; saved looks are kept. */
  reset(slug: string): Promise<TBranding> {
    return unwrap(this.delete(`/api/branding/workspaces/${slug}/`));
  }

  looks(slug: string): Promise<TBrandLook[]> {
    return unwrap(this.get(`/api/branding/workspaces/${slug}/looks/`));
  }

  createLook(slug: string, payload: TLookPayload): Promise<TBrandLook> {
    return unwrap(this.post(`/api/branding/workspaces/${slug}/looks/`, payload));
  }

  updateLook(slug: string, id: string, payload: TLookPayload): Promise<TBrandLook> {
    return unwrap(this.patch(`/api/branding/workspaces/${slug}/looks/${id}/`, payload));
  }

  deleteLook(slug: string, id: string): Promise<void> {
    return unwrap(this.delete(`/api/branding/workspaces/${slug}/looks/${id}/`));
  }

  activateLook(slug: string, id: string): Promise<TBrandLook> {
    return unwrap(this.post(`/api/branding/workspaces/${slug}/looks/${id}/activate/`));
  }

  signInChoice(slug: string): Promise<{ enabled: boolean; can_change: boolean }> {
    return unwrap(this.get(`/api/branding/workspaces/${slug}/sign-in/`));
  }

  setSignInChoice(slug: string, enabled: boolean): Promise<{ enabled: boolean }> {
    return unwrap(this.post(`/api/branding/workspaces/${slug}/sign-in/`, { enabled }));
  }

  getPublic(slug: string): Promise<Partial<TSignInLook>> {
    return unwrap(this.get(`/api/branding/public/${slug}/`));
  }

  /** The sign-in page's look; works signed out. */
  signInLook(): Promise<TSignInLook> {
    return unwrap(this.get(`/api/branding/public/sign-in/`));
  }
}

export const brandingService = new BrandingService();
