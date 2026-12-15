/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { CSSProperties, ReactNode } from "react";
import { cn } from "@plane/utils";
import { DEFAULT_PRIMARY_COLOR, DEFAULT_PRODUCT_NAME } from "@/services/branding.service";
import type { TSignInLook } from "@/services/branding.service";
import { isHexColor, readableOn } from "./brand-css";
import { fontFamily } from "./fonts";
import { Wordmark } from "./wordmark";

const DEFAULT_HEADLINE = "Plan, track and ship work with your team.";
const BASE = "#09090d";

const KEYFRAMES = `
@keyframes brand-drift{0%{transform:translate3d(0,0,0) scale(1)}50%{transform:translate3d(-5%,4%,0) scale(1.1)}100%{transform:translate3d(0,0,0) scale(1)}}
@keyframes brand-drift-2{0%{transform:translate3d(0,0,0) scale(1.05)}50%{transform:translate3d(6%,-5%,0) scale(1)}100%{transform:translate3d(0,0,0) scale(1.05)}}
.brand-drift{animation:brand-drift 22s ease-in-out infinite}
.brand-drift-2{animation:brand-drift-2 28s ease-in-out infinite}
@media (prefers-reduced-motion: reduce){.brand-drift,.brand-drift-2{animation:none}}
`;

export const brandOf = (look: Partial<TSignInLook>) =>
  isHexColor(look.primary_color) ? look.primary_color : DEFAULT_PRIMARY_COLOR;

/** The brand backdrop: aurora, grid, solid colour or a picture. Fills its (relative) parent. */
export function BrandBackdrop({ look, className }: { look: Partial<TSignInLook>; className?: string }) {
  const brand = brandOf(look);
  const kind = look.signin_background ?? "aurora";
  if (kind === "image" && look.signin_image_url) {
    return (
      <div className={cn("absolute inset-0 overflow-hidden", className)} aria-hidden>
        <img src={look.signin_image_url} alt="" className="absolute inset-0 size-full object-cover" />
        <div
          className="absolute inset-0"
          style={{ background: `linear-gradient(160deg, ${BASE}cc 0%, ${BASE}66 45%, ${BASE}e6 100%)` }}
        />
      </div>
    );
  }
  if (kind === "solid") {
    return (
      <div
        className={cn("absolute inset-0", className)}
        aria-hidden
        style={{
          background: `linear-gradient(150deg, color-mix(in oklch, ${brand}, white 8%) 0%, ${brand} 45%, color-mix(in oklch, ${brand}, black 35%) 100%)`,
        }}
      />
    );
  }
  if (kind === "grid") {
    return (
      <div className={cn("absolute inset-0 overflow-hidden", className)} aria-hidden style={{ background: BASE }}>
        <div
          className="brand-drift absolute -inset-1/4"
          style={{
            background: `radial-gradient(40% 40% at 70% 25%, color-mix(in oklch, ${brand} 70%, transparent), transparent 70%)`,
            filter: "blur(40px)",
          }}
        />
        <div
          className="absolute inset-0"
          style={{
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.07) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.07) 1px, transparent 1px)",
            backgroundSize: "44px 44px",
            maskImage: "radial-gradient(ellipse 80% 70% at 50% 40%, black 30%, transparent 80%)",
            WebkitMaskImage: "radial-gradient(ellipse 80% 70% at 50% 40%, black 30%, transparent 80%)",
          }}
        />
      </div>
    );
  }
  // aurora: soft moving light in the brand colour and two neighbouring hues
  return (
    <div className={cn("absolute inset-0 overflow-hidden", className)} aria-hidden style={{ background: BASE }}>
      <div
        className="brand-drift absolute -inset-1/4"
        style={{
          background: [
            `radial-gradient(35% 40% at 25% 25%, color-mix(in oklch, ${brand} 85%, transparent), transparent 70%)`,
            `radial-gradient(30% 35% at 75% 35%, color-mix(in oklch, ${brand}, #6d28d9 55%), transparent 70%)`,
          ].join(","),
          filter: "blur(60px)",
          opacity: 0.9,
        }}
      />
      <div
        className="brand-drift-2 absolute -inset-1/4"
        style={{
          background: `radial-gradient(35% 30% at 55% 80%, color-mix(in oklch, ${brand}, #f59e0b 45%), transparent 70%)`,
          filter: "blur(70px)",
          opacity: 0.55,
        }}
      />
      <div
        className="absolute inset-0 opacity-[0.12] mix-blend-overlay"
        style={{
          backgroundImage:
            "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\")",
        }}
      />
    </div>
  );
}

/** A small, glassy glimpse of the product for the brand side. Decorative. */
function Glimpse({ brand }: { brand: string }) {
  const rows = [
    { title: "Prepare the release notes", status: "In progress", dot: brand },
    { title: "Review the sprint board", status: "To do", dot: "rgba(255,255,255,0.5)" },
    { title: "Close the customer request", status: "Done", dot: "#22c55e" },
  ];
  return (
    <div
      className="shadow-2xl w-full max-w-sm rounded-2xl border border-white/10 bg-white/[0.06] p-2 backdrop-blur-xl"
      aria-hidden
    >
      {rows.map((r, i) => (
        <div
          key={r.title}
          className={cn("flex items-center gap-3 rounded-xl px-3 py-2.5", i === 0 && "bg-white/[0.07]")}
        >
          <span className="size-2 shrink-0 rounded-full" style={{ background: r.dot }} />
          <span className="min-w-0 flex-1 truncate text-[13px] text-white/85">{r.title}</span>
          <span className="rounded-full border border-white/10 px-2 py-0.5 text-[11px] text-white/60">{r.status}</span>
        </div>
      ))}
    </div>
  );
}

type ShellProps = {
  look: Partial<TSignInLook>;
  /** The form (or a stand-in in previews). */
  children: ReactNode;
  /** Top-right action, e.g. "New here? Sign up". */
  action?: ReactNode;
  /** Settings preview: fill the parent instead of the screen. */
  preview?: boolean;
};

/** The sign-in page around the form, in the look's layout. */
export function SignInShell({ look, children, action, preview = false }: ShellProps) {
  const brand = brandOf(look);
  const name = look.product_name || DEFAULT_PRODUCT_NAME;
  const headline = look.signin_headline || DEFAULT_HEADLINE;
  const tagline = look.login_tagline || "";
  const layout = look.signin_layout ?? "split";
  const fonts: CSSProperties = {
    fontFamily: fontFamily(look.font_body),
  };
  const heading: CSSProperties = { fontFamily: fontFamily(look.font_heading) };
  const wordmark = (light: boolean) => (
    <Wordmark name={name} logo={look.logo_url} color={brand} className={light ? "text-white" : undefined} />
  );
  const frame = preview ? "relative h-full w-full" : "relative h-screen w-full";

  if (layout === "centered") {
    return (
      <div
        className={cn(frame, "flex flex-col items-center justify-center overflow-x-hidden overflow-y-auto px-6 py-10")}
        style={fonts}
      >
        <style>{KEYFRAMES}</style>
        <BrandBackdrop look={look} />
        <div className="relative z-10 flex w-full max-w-[26rem] flex-col items-center gap-6">
          {wordmark(true)}
          <div className="shadow-2xl w-full rounded-2xl border border-white/10 bg-surface-1 p-8 backdrop-blur-xl [&>div]:mt-0 [&>div]:py-0">
            {children}
          </div>
          {action && (
            <div className="[&_a]:border-white/20 [&_a]:text-white [&_a:hover]:bg-white/10 [&_span]:text-white/70">
              {action}
            </div>
          )}
        </div>
      </div>
    );
  }

  if (layout === "minimal") {
    return (
      <div className={cn(frame, "flex flex-col overflow-x-hidden overflow-y-auto bg-surface-1")} style={fonts}>
        <div className="absolute inset-x-0 top-0 h-1" style={{ background: brand }} aria-hidden />
        <div
          className="pointer-events-none absolute inset-x-0 top-0 h-80"
          style={{
            background: `radial-gradient(50% 100% at 50% 0%, color-mix(in oklch, ${brand} 12%, transparent), transparent)`,
          }}
          aria-hidden
        />
        <div className="relative z-10 flex items-center justify-between px-8 pt-7">
          {wordmark(false)}
          {action}
        </div>
        <div className="relative z-10 flex flex-1 items-center justify-center px-6 pb-16 [&>div]:mt-0">{children}</div>
      </div>
    );
  }

  // split: brand story on the left, the form on the right
  return (
    <div className={cn(frame, "flex overflow-hidden bg-surface-1")} style={fonts}>
      <style>{KEYFRAMES}</style>
      <aside
        className={cn(
          "relative hidden flex-col justify-between overflow-hidden p-10 text-white",
          preview ? "flex w-[46%]" : "lg:flex lg:w-[46%] xl:w-[44%]"
        )}
      >
        <BrandBackdrop look={look} />
        <div className="relative z-10">{wordmark(true)}</div>
        <div className="relative z-10 flex flex-col gap-8">
          <div className="flex flex-col gap-4">
            <h1
              className="max-w-[16ch] text-[40px] leading-[1.08] font-semibold tracking-tight text-white"
              style={heading}
            >
              {headline}
            </h1>
            {tagline && <p className="max-w-md text-[16px] leading-relaxed text-white/70">{tagline}</p>}
          </div>
          <Glimpse brand={brand} />
        </div>
        <div className="relative z-10 text-[12px] text-white/50">
          © {new Date().getFullYear()} {name}
        </div>
      </aside>
      <main className="relative flex min-w-0 flex-1 flex-col overflow-y-auto">
        <div className="flex items-center justify-between gap-4 px-8 pt-7">
          <div className={cn(preview ? "invisible" : "lg:invisible")}>{wordmark(false)}</div>
          {action}
        </div>
        <div className="flex flex-1 items-center justify-center px-6 pb-16 [&>div]:mt-0">{children}</div>
      </main>
    </div>
  );
}

/** Stand-in form for the settings preview. */
export function PreviewForm({ look }: { look: Partial<TSignInLook> }) {
  const brand = brandOf(look);
  const name = look.product_name || DEFAULT_PRODUCT_NAME;
  return (
    <div className="flex w-full max-w-[22.5rem] flex-col gap-6" aria-hidden>
      <div className="flex flex-col gap-1">
        <span className="text-h4-semibold text-primary" style={{ fontFamily: fontFamily(look.font_heading) }}>
          Sign in
        </span>
        <span className="text-body-md-regular text-secondary">Welcome back to {name}.</span>
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-body-xs-medium text-secondary">Email</span>
        <div className="h-10 rounded-md border border-subtle bg-surface-1 px-3 text-body-sm-regular leading-10 text-placeholder">
          name@company.com
        </div>
      </div>
      <div
        className="flex h-10 items-center justify-center rounded-md text-body-sm-medium"
        style={{ background: brand, color: readableOn(brand) }}
      >
        Continue
      </div>
    </div>
  );
}
