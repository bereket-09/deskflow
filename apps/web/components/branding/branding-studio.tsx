/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { observer } from "mobx-react";
import useSWR, { mutate as globalMutate } from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import {
  brandingService,
  DEFAULT_PRIMARY_COLOR,
  DEFAULT_PRODUCT_NAME,
  DEFAULT_STYLE,
  MAX_LOOKS,
} from "@/services/branding.service";
import type {
  TAccentScope,
  TBrandLook,
  TDensity,
  TFontKey,
  TLookStyle,
  TRadius,
  TSidebarStyle,
  TSignInBackground,
  TSignInLayout,
} from "@/services/branding.service";
import { isHexColor, readableOn } from "./brand-css";
import { FONT_KEYS, FONTS, fontFamily, loadFont } from "./fonts";
import { PreviewForm, SignInShell } from "./sign-in-showcase";
import { SIGN_IN_LOOK_KEY } from "./use-sign-in-look";
import { brandingKey } from "./use-branding";
import { Wordmark } from "./wordmark";

type TForm = TLookStyle & { name: string };

const STYLE_KEYS = Object.keys(DEFAULT_STYLE) as (keyof TLookStyle)[];
const toForm = (look: TBrandLook): TForm => {
  const out = { name: look.name } as TForm;
  STYLE_KEYS.forEach((k) => {
    (out as Record<string, string>)[k] = look[k] as string;
  });
  // blank means default; show blank in the form rather than the default value
  if (look.product_name === DEFAULT_PRODUCT_NAME) out.product_name = "";
  if (look.primary_color === DEFAULT_PRIMARY_COLOR) out.primary_color = "";
  return out;
};

const inputClass =
  "w-full rounded-md border border-subtle bg-surface-1 px-3 py-1.5 text-body-sm-regular text-primary placeholder:text-placeholder focus:border-accent-strong focus:outline-none";

// ---------------------------------------------------------------- small controls

function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-body-xs-medium text-secondary">{label}</span>
      {children}
      {error ? (
        <span className="text-caption-sm-regular text-danger-primary">{error}</span>
      ) : (
        hint && <span className="text-caption-sm-regular text-tertiary">{hint}</span>
      )}
    </label>
  );
}

type TOption<T extends string> = { value: T; label: string; visual?: ReactNode };

function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
  hint,
}: {
  label: string;
  value: T;
  options: TOption<T>[];
  onChange: (v: T) => void;
  hint?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-body-xs-medium text-secondary">{label}</span>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={label}>
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={value === o.value}
            onClick={() => onChange(o.value)}
            className={cn(
              "flex min-w-[5.5rem] flex-col items-center gap-1.5 rounded-lg border px-3 py-2 text-body-xs-medium transition-colors",
              value === o.value
                ? "border-accent-strong bg-accent-subtle text-primary"
                : "border-subtle text-secondary hover:bg-layer-1"
            )}
          >
            {o.visual}
            {o.label}
          </button>
        ))}
      </div>
      {hint && <span className="text-caption-sm-regular text-tertiary">{hint}</span>}
    </div>
  );
}

function ColorInput({
  value,
  onChange,
  fallback,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  fallback: string;
  placeholder: string;
}) {
  return (
    <div className="flex items-center gap-2">
      <input
        type="color"
        aria-label="Pick a colour"
        value={isHexColor(value) ? value : fallback}
        onChange={(e) => onChange(e.target.value.toUpperCase())}
        className="size-9 shrink-0 cursor-pointer rounded-md border border-subtle bg-transparent p-0.5"
      />
      <input
        className={cn(inputClass, "font-mono", value && !isHexColor(value) && "border-danger-strong")}
        value={value}
        maxLength={7}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value.toUpperCase())}
      />
    </div>
  );
}

function FontSelect({ label, value, onChange }: { label: string; value: TFontKey; onChange: (v: TFontKey) => void }) {
  useEffect(() => loadFont(value), [value]);
  return (
    <Field label={label}>
      <select className={inputClass} value={value} onChange={(e) => onChange(e.target.value as TFontKey)}>
        <optgroup label="Sans serif">
          {FONT_KEYS.filter((k) => FONTS[k].kind === "sans").map((k) => (
            <option key={k} value={k}>
              {FONTS[k].label}
            </option>
          ))}
        </optgroup>
        <optgroup label="Serif">
          {FONT_KEYS.filter((k) => FONTS[k].kind === "serif").map((k) => (
            <option key={k} value={k}>
              {FONTS[k].label}
            </option>
          ))}
        </optgroup>
      </select>
      <span className="truncate text-[18px] text-primary" style={{ fontFamily: fontFamily(value) }}>
        The quick brown fox ships the release
      </span>
    </Field>
  );
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4 rounded-xl border border-subtle p-5">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-body-md-semibold text-primary">{title}</h3>
        {description && <p className="text-body-xs-regular text-tertiary">{description}</p>}
      </div>
      {children}
    </section>
  );
}

// ---------------------------------------------------------------- previews

const PREVIEW_RADIUS: Record<TRadius, number> = { sharp: 3, soft: 6, round: 11 };
const PREVIEW_PAD: Record<TDensity, number> = { compact: 6, comfortable: 9, spacious: 12 };

/** A small model of the app in the look (light or dark). */
function AppPreview({ form, dark }: { form: TForm; dark: boolean }) {
  const brand = isHexColor(form.primary_color) ? form.primary_color : DEFAULT_PRIMARY_COLOR;
  const accent = dark && isHexColor(form.dark_primary_color) ? form.dark_primary_color : brand;
  const r = PREVIEW_RADIUS[form.radius];
  const pad = PREVIEW_PAD[form.density];
  const surface = dark ? "#17181c" : "#ffffff";
  const text = dark ? "#e8e9ec" : "#1a1b1f";
  const muted = dark ? "#8b8e96" : "#6b6f78";
  const line = dark ? "#2a2c32" : "#e7e8ec";
  const link = form.accent_scope === "everywhere" ? accent : dark ? "#7ea2ff" : "#3a5ccc";
  const sidebarBg =
    form.sidebar === "dark"
      ? "#111216"
      : form.sidebar === "tinted"
        ? `color-mix(in oklch, ${accent} ${dark ? 10 : 6}%, ${dark ? "#1b1c21" : "#fafafa"})`
        : dark
          ? "#1b1c21"
          : "#fafafa";
  const sidebarText = form.sidebar === "dark" ? "#d9dbe0" : text;
  const name = form.product_name || DEFAULT_PRODUCT_NAME;
  const rows = [
    { t: "Prepare the release notes", s: "In progress", c: "#3b82f6" },
    { t: "Review the sprint board", s: "To do", c: muted },
    { t: "Close the customer request", s: "Done", c: "#22c55e" },
    { t: "Update the status page", s: "In progress", c: "#3b82f6" },
  ];
  const style: CSSProperties = { fontFamily: fontFamily(form.font_body), background: surface, color: text };
  return (
    <div className="flex h-[300px] overflow-hidden border" style={{ ...style, borderColor: line, borderRadius: r + 4 }}>
      <div
        className="flex w-[34%] flex-col gap-1 border-r p-3"
        style={{ background: sidebarBg, borderColor: line, color: sidebarText }}
      >
        <div className="mb-2 flex items-center gap-2">
          <Wordmark
            name={name}
            logo={form.logo_url}
            color={brand}
            className="[&>span:last-child]:text-[12px]"
            compact
          />
          <span className="truncate text-[12px] font-semibold">{name}</span>
        </div>
        {["Home", "Your work", "Sprint board", "Customers"].map((x, i) => (
          <div
            key={x}
            className="truncate px-2 text-[11px]"
            style={{
              borderRadius: r,
              padding: `${pad / 2}px 8px`,
              background:
                i === 2
                  ? form.sidebar === "dark"
                    ? "#24262c"
                    : `color-mix(in oklch, ${accent} 12%, transparent)`
                  : undefined,
            }}
          >
            {x}
          </div>
        ))}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-2 p-3">
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-[15px] font-semibold" style={{ fontFamily: fontFamily(form.font_heading) }}>
            Sprint board
          </span>
          <span
            className="shrink-0 px-2.5 text-[11px] font-medium"
            style={{ background: accent, color: readableOn(accent), borderRadius: r, padding: `${pad / 2 + 1}px 10px` }}
          >
            New work item
          </span>
        </div>
        <div className="flex flex-col border" style={{ borderColor: line, borderRadius: r }}>
          {rows.map((row, i) => (
            <div
              key={row.t}
              className="flex items-center gap-2 text-[11px]"
              style={{ padding: `${pad}px 10px`, borderTop: i ? `1px solid ${line}` : undefined }}
            >
              <span className="size-2 shrink-0 rounded-full" style={{ background: row.c }} />
              <span className="min-w-0 flex-1 truncate">{row.t}</span>
              <span
                className="shrink-0 px-1.5 text-[10px]"
                style={{ color: muted, border: `1px solid ${line}`, borderRadius: r }}
              >
                {row.s}
              </span>
            </div>
          ))}
        </div>
        <span className="text-[11px] underline" style={{ color: link }}>
          View all work items
        </span>
      </div>
    </div>
  );
}

/** The real sign-in page, drawn small. */
function SignInPreview({ form }: { form: TForm }) {
  const ref = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(0.4);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () => setScale(el.clientWidth / 1280);
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return (
    <div
      ref={ref}
      className="relative w-full overflow-hidden rounded-lg border border-subtle"
      style={{ height: 800 * scale }}
    >
      <div
        className="pointer-events-none absolute top-0 left-0 origin-top-left"
        style={{ width: 1280, height: 800, transform: `scale(${scale})` }}
      >
        <SignInShell look={form} preview action={<span className="text-body-sm-medium text-tertiary">Sign up</span>}>
          <PreviewForm look={form} />
        </SignInShell>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- page

const looksKey = (slug: string) => `BRAND_LOOKS_${slug}`;

const radiusVisual = (px: number) => (
  <span className="block h-5 w-8 border-2 border-r-0 border-b-0 border-current" style={{ borderTopLeftRadius: px }} />
);

const densityVisual = (gap: number) => (
  <span className="flex w-8 flex-col" style={{ gap }}>
    {[0, 1, 2].map((i) => (
      <span key={i} className="h-0.5 w-full rounded bg-current" />
    ))}
  </span>
);

const sidebarVisual = (bg: string) => (
  <span className="flex h-5 w-8 overflow-hidden rounded-sm border border-subtle">
    <span className="w-2.5" style={{ background: bg }} />
    <span className="flex-1 bg-surface-1" />
  </span>
);

export const BrandingStudio = observer(function BrandingStudio({ slug }: { slug: string }) {
  const { data: looks, mutate } = useSWR(looksKey(slug), () => brandingService.looks(slug), {
    revalidateOnFocus: false,
  });
  const { data: signIn, mutate: mutateSignIn } = useSWR(
    `BRAND_SIGN_IN_${slug}`,
    () => brandingService.signInChoice(slug),
    {
      revalidateOnFocus: false,
    }
  );
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [form, setForm] = useState<TForm | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [previewTab, setPreviewTab] = useState<"app" | "sign-in">("app");
  const [dark, setDark] = useState(false);

  const selected = useMemo(
    () => looks?.find((l) => l.id === selectedId) ?? looks?.find((l) => l.is_active) ?? looks?.[0] ?? null,
    [looks, selectedId]
  );
  useEffect(() => {
    setForm(selected ? toForm(selected) : null);
    setErrors({});
    setConfirmDelete(false);
  }, [selected]);

  const refreshApp = async () => {
    await Promise.all([mutate(), globalMutate(brandingKey(slug)), globalMutate(SIGN_IN_LOOK_KEY)]);
  };

  const run = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true);
    setErrors({});
    try {
      await action();
      await refreshApp();
      setToast({ type: "success", title: success });
    } catch (err) {
      const fields: Record<string, string> = {};
      Object.entries((err ?? {}) as Record<string, unknown>).forEach(
        ([k, v]) => (fields[k] = String(Array.isArray(v) ? v[0] : v))
      );
      setErrors(fields);
      setToast({
        type: "error",
        title: "Not saved",
        message: fields.detail ?? fields.name ?? "Check the highlighted fields.",
      });
    } finally {
      setBusy(false);
    }
  };

  const createLook = () =>
    run(async () => {
      const n = (looks?.length ?? 0) + 1;
      const made = await brandingService.createLook(slug, {
        name: selected ? `${selected.name} copy` : `Look ${n}`,
        ...(selected ? { copy_from: selected.id } : {}),
      });
      setSelectedId(made.id);
    }, "Look created");

  if (!looks) return <div className="h-40 animate-pulse rounded-xl bg-layer-1" />;

  if (looks.length === 0 || !form || !selected) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-xl border border-dashed border-subtle p-8">
        <h3 className="text-body-md-semibold text-primary">No looks yet</h3>
        <p className="max-w-lg text-body-sm-regular text-tertiary">
          A look holds your product name, logo, colours, fonts, corners, spacing, sidebar style and sign-in page. Make
          one, then a second to switch between them in one click.
        </p>
        <Button
          variant="primary"
          size="lg"
          stretch="auto"
          label="Create the first look"
          onClick={() => void createLook()}
          disabled={busy}
        />
      </div>
    );
  }

  const set =
    <K extends keyof TForm>(key: K) =>
    (value: TForm[K]) =>
      setForm((f) => (f ? { ...f, [key]: value } : f));
  const dirty = JSON.stringify(form) !== JSON.stringify(toForm(selected));
  const colorsOk =
    (!form.primary_color || isHexColor(form.primary_color)) &&
    (!form.dark_primary_color || isHexColor(form.dark_primary_color));
  const save = () => run(() => brandingService.updateLook(slug, selected.id, form), `Saved “${form.name}”`);
  const activate = () => run(() => brandingService.activateLook(slug, selected.id), `Now using “${selected.name}”`);
  const remove = () =>
    run(async () => {
      await brandingService.deleteLook(slug, selected.id);
      setSelectedId(null);
    }, "Look deleted");
  const useDefaults = () => run(() => brandingService.reset(slug), "Back to the default look");
  const toggleSignIn = (enabled: boolean) =>
    run(
      async () => {
        await brandingService.setSignInChoice(slug, enabled);
        await mutateSignIn();
      },
      enabled ? "The sign-in page now uses this workspace's look" : "The sign-in page uses the default look"
    );

  const brand = isHexColor(form.primary_color) ? form.primary_color : DEFAULT_PRIMARY_COLOR;
  const layoutVisual = (kind: TSignInLayout) => (
    <span className="relative flex h-6 w-10 overflow-hidden rounded-sm border border-subtle bg-surface-1">
      {kind === "split" && <span className="w-1/2" style={{ background: brand }} />}
      {kind === "centered" && (
        <span className="absolute inset-0 grid place-items-center" style={{ background: brand }}>
          <span className="h-3 w-4 rounded-[2px] bg-white" />
        </span>
      )}
      {kind === "minimal" && <span className="absolute inset-x-0 top-0 h-0.5" style={{ background: brand }} />}
    </span>
  );

  return (
    <div className="flex flex-col gap-6">
      {/* Looks */}
      <div className="flex flex-wrap items-stretch gap-3">
        {looks.map((look) => {
          const color = isHexColor(look.primary_color) ? look.primary_color : DEFAULT_PRIMARY_COLOR;
          return (
            <button
              key={look.id}
              type="button"
              onClick={() => setSelectedId(look.id)}
              className={cn(
                "flex w-48 flex-col gap-2 rounded-xl border p-3 text-left transition-colors",
                look.id === selected.id ? "border-accent-strong bg-accent-subtle/40" : "border-subtle hover:bg-layer-1"
              )}
              aria-pressed={look.id === selected.id}
            >
              <span className="flex h-10 overflow-hidden rounded-md border border-subtle">
                <span
                  className="w-1/3"
                  style={{
                    background: look.sidebar === "dark" ? "#111216" : `color-mix(in oklch, ${color} 10%, #fafafa)`,
                  }}
                />
                <span className="flex flex-1 items-center justify-end bg-white px-2">
                  <span className="h-3 w-8 rounded-sm" style={{ background: color }} />
                </span>
              </span>
              <span className="flex items-center justify-between gap-2">
                <span className="truncate text-body-sm-medium text-primary">{look.name}</span>
                {look.is_active && (
                  <span className="shrink-0 rounded-full bg-success-subtle px-2 py-0.5 text-caption-sm-medium text-success-primary">
                    In use
                  </span>
                )}
              </span>
              <span
                className="truncate text-caption-sm-regular text-tertiary"
                style={{ fontFamily: fontFamily(look.font_body) }}
              >
                {FONTS[look.font_body]?.label} · {look.radius} · {look.density}
              </span>
            </button>
          );
        })}
        {looks.length < MAX_LOOKS && (
          <button
            type="button"
            onClick={() => void createLook()}
            disabled={busy}
            className="flex w-48 flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-subtle p-3 text-body-sm-medium text-secondary hover:bg-layer-1"
          >
            <span className="text-[20px] leading-none">+</span>
            New look
            <span className="text-caption-sm-regular text-tertiary">starts as a copy of “{selected.name}”</span>
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
        {/* Editor */}
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              size="lg"
              stretch="auto"
              label={busy ? "Saving..." : "Save look"}
              onClick={() => void save()}
              disabled={!dirty || !colorsOk || busy}
            />
            {!selected.is_active && (
              <Button
                variant="secondary"
                size="lg"
                stretch="auto"
                label="Use this look"
                onClick={() => void activate()}
                disabled={busy || dirty}
              />
            )}
            {confirmDelete ? (
              <Button
                variant="danger"
                size="lg"
                stretch="auto"
                label={`Delete “${selected.name}”?`}
                onClick={() => void remove()}
                disabled={busy}
              />
            ) : (
              <Button
                variant="ghost"
                size="lg"
                stretch="auto"
                label="Delete"
                onClick={() => setConfirmDelete(true)}
                disabled={busy}
              />
            )}
            {dirty && <span className="text-caption-sm-regular text-tertiary">Unsaved changes</span>}
          </div>

          <Section
            title="Identity"
            description="What people see in the sidebar, the browser tab and on the sign-in page."
          >
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field label="Look name" error={errors.name}>
                <input
                  className={inputClass}
                  value={form.name}
                  maxLength={60}
                  onChange={(e) => set("name")(e.target.value)}
                />
              </Field>
              <Field label="Product name" hint={`Empty uses ${DEFAULT_PRODUCT_NAME}.`} error={errors.product_name}>
                <input
                  className={inputClass}
                  value={form.product_name}
                  maxLength={80}
                  placeholder={DEFAULT_PRODUCT_NAME}
                  onChange={(e) => set("product_name")(e.target.value)}
                />
              </Field>
              <Field
                label="Logo"
                hint="An https:// link or a path such as /logo.svg. Square works best."
                error={errors.logo_url}
              >
                <input
                  className={inputClass}
                  value={form.logo_url}
                  placeholder="https://example.com/logo.svg"
                  onChange={(e) => set("logo_url")(e.target.value)}
                />
              </Field>
              <Field label="Browser tab icon" hint="A 32×32 PNG or an .ico file." error={errors.favicon_url}>
                <input
                  className={inputClass}
                  value={form.favicon_url}
                  placeholder="https://example.com/favicon.png"
                  onChange={(e) => set("favicon_url")(e.target.value)}
                />
              </Field>
            </div>
          </Section>

          <Section title="Colour">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field label="Brand colour" hint={`Empty uses ${DEFAULT_PRIMARY_COLOR}.`} error={errors.primary_color}>
                <ColorInput
                  value={form.primary_color}
                  onChange={set("primary_color")}
                  fallback={DEFAULT_PRIMARY_COLOR}
                  placeholder={DEFAULT_PRIMARY_COLOR}
                />
              </Field>
              <Field
                label="Dark mode colour"
                hint="Optional: a lighter shade for dark mode."
                error={errors.dark_primary_color}
              >
                <ColorInput
                  value={form.dark_primary_color}
                  onChange={set("dark_primary_color")}
                  fallback={brand}
                  placeholder="Same as brand colour"
                />
              </Field>
            </div>
            <Choice<TAccentScope>
              label="Where the colour goes"
              value={form.accent_scope}
              onChange={set("accent_scope")}
              options={[
                { value: "buttons", label: "Primary buttons" },
                { value: "everywhere", label: "Every accent" },
              ]}
              hint={
                form.accent_scope === "buttons"
                  ? "Only main buttons use the brand colour; links, focus and selection keep their usual colours."
                  : "Links, focus rings, selection and progress bars use the brand colour too."
              }
            />
          </Section>

          <Section title="Typography">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <FontSelect label="Text" value={form.font_body} onChange={set("font_body")} />
              <FontSelect label="Headings" value={form.font_heading} onChange={set("font_heading")} />
            </div>
            <p className="text-caption-sm-regular text-tertiary">
              Inter and the system font are built in; the others load from Google Fonts when a look uses them.
            </p>
          </Section>

          <Section title="Layout">
            <Choice<TRadius>
              label="Corners"
              value={form.radius}
              onChange={set("radius")}
              options={[
                { value: "sharp", label: "Sharp", visual: radiusVisual(1) },
                { value: "soft", label: "Soft", visual: radiusVisual(5) },
                { value: "round", label: "Round", visual: radiusVisual(11) },
              ]}
            />
            <Choice<TDensity>
              label="Density"
              value={form.density}
              onChange={set("density")}
              options={[
                { value: "compact", label: "Compact", visual: densityVisual(2) },
                { value: "comfortable", label: "Comfortable", visual: densityVisual(4) },
                { value: "spacious", label: "Spacious", visual: densityVisual(6) },
              ]}
              hint="Spacing of every list, form and menu."
            />
            <Choice<TSidebarStyle>
              label="Sidebar"
              value={form.sidebar}
              onChange={set("sidebar")}
              options={[
                { value: "standard", label: "Standard", visual: sidebarVisual("#f4f4f5") },
                {
                  value: "tinted",
                  label: "Tinted",
                  visual: sidebarVisual(`color-mix(in oklch, ${brand} 25%, #fafafa)`),
                },
                { value: "dark", label: "Dark", visual: sidebarVisual("#111216") },
              ]}
            />
          </Section>

          <Section
            title="Sign-in page"
            description="The first thing people see. Shown to everyone once an instance admin picks this workspace below."
          >
            <Choice<TSignInLayout>
              label="Layout"
              value={form.signin_layout}
              onChange={set("signin_layout")}
              options={[
                { value: "split", label: "Split", visual: layoutVisual("split") },
                { value: "centered", label: "Centred card", visual: layoutVisual("centered") },
                { value: "minimal", label: "Minimal", visual: layoutVisual("minimal") },
              ]}
            />
            {form.signin_layout !== "minimal" && (
              <Choice<TSignInBackground>
                label="Background"
                value={form.signin_background}
                onChange={set("signin_background")}
                options={[
                  { value: "aurora", label: "Aurora" },
                  { value: "grid", label: "Grid" },
                  { value: "solid", label: "Brand colour" },
                  { value: "image", label: "Picture" },
                ]}
              />
            )}
            {form.signin_background === "image" && form.signin_layout !== "minimal" && (
              <Field
                label="Picture"
                hint="An https:// link to a large landscape picture."
                error={errors.signin_image_url}
              >
                <input
                  className={inputClass}
                  value={form.signin_image_url}
                  placeholder="https://example.com/office.jpg"
                  onChange={(e) => set("signin_image_url")(e.target.value)}
                />
              </Field>
            )}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field label="Headline" hint="Large text on the brand side." error={errors.signin_headline}>
                <input
                  className={inputClass}
                  value={form.signin_headline}
                  maxLength={120}
                  placeholder="Plan, track and ship work with your team."
                  onChange={(e) => set("signin_headline")(e.target.value)}
                />
              </Field>
              <Field label="Tagline" hint="A line under the headline." error={errors.login_tagline}>
                <input
                  className={inputClass}
                  value={form.login_tagline}
                  maxLength={200}
                  onChange={(e) => set("login_tagline")(e.target.value)}
                />
              </Field>
            </div>
            {signIn && (
              // oxlint-disable-next-line jsx_a11y/label-has-associated-control -- label wraps its checkbox and text spans (nested association)
              <label
                className={cn("flex items-start gap-3 rounded-lg bg-layer-1 p-3", !signIn.can_change && "opacity-70")}
              >
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={signIn.enabled}
                  disabled={!signIn.can_change || busy}
                  onChange={(e) => void toggleSignIn(e.target.checked)}
                />
                <span className="flex flex-col gap-0.5">
                  <span className="text-body-sm-medium text-primary">
                    Use this workspace&apos;s look on the sign-in page
                  </span>
                  <span className="text-caption-sm-regular text-tertiary">
                    {signIn.can_change
                      ? "The look in use here is what everyone sees before signing in."
                      : "Only an instance admin can change this."}
                  </span>
                </span>
              </label>
            )}
          </Section>

          <button
            type="button"
            className="w-fit text-caption-sm-medium text-tertiary hover:text-primary hover:underline"
            onClick={() => void useDefaults()}
            disabled={busy}
          >
            Stop using a saved look (back to the default)
          </button>
        </div>

        {/* Preview */}
        <div className="xl:sticky xl:top-4 xl:self-start">
          <div className="flex flex-col gap-3 rounded-xl border border-subtle p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex rounded-md bg-layer-1 p-0.5" role="tablist" aria-label="Preview">
                {(["app", "sign-in"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    role="tab"
                    aria-selected={previewTab === tab}
                    onClick={() => setPreviewTab(tab)}
                    className={cn(
                      "rounded px-3 py-1 text-body-xs-medium",
                      previewTab === tab ? "shadow-sm bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
                    )}
                  >
                    {tab === "app" ? "App" : "Sign-in page"}
                  </button>
                ))}
              </div>
              {previewTab === "app" && (
                <button
                  type="button"
                  onClick={() => setDark((d) => !d)}
                  className="rounded-md border border-subtle px-2.5 py-1 text-body-xs-medium text-secondary hover:bg-layer-1"
                >
                  {dark ? "Dark" : "Light"} mode
                </button>
              )}
            </div>
            {previewTab === "app" ? <AppPreview form={form} dark={dark} /> : <SignInPreview form={form} />}
            <p className="text-caption-sm-regular text-tertiary">
              Preview of unsaved changes. Save, then “Use this look” to apply it for everyone in this workspace.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
});
