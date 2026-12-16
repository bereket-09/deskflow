/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TPowerKCommandConfig } from "./types";

/** The callbacks a command carries; they close over render-time state and change every render. */
const CALLBACKS = ["isVisible", "isEnabled", "action", "onSelect"] as const;

const iconIds = new WeakMap<object, number>();
let nextIconId = 1;
const iconId = (icon: unknown) => {
  if (!icon || (typeof icon !== "function" && typeof icon !== "object")) return 0;
  let id = iconIds.get(icon);
  if (!id) {
    id = nextIconId++;
    iconIds.set(icon, id);
  }
  return id;
};

/**
 * Fork: a key for everything the registry indexes or shows (ids, titles, shortcuts, groups, pages,
 * icons). It stays the same while only the callbacks change, which is what happens on most
 * renders (for example switching the work item in the side panel).
 */
export function commandsSignature(commands: TPowerKCommandConfig[]): string {
  return commands
    .map((c) => {
      const rec = c as Record<string, unknown>;
      return [
        c.id,
        c.i18n_title,
        c.i18n_description ?? "",
        c.shortcut ?? "",
        c.keySequence ?? "",
        c.modifierShortcut ?? "",
        c.closeOnSelect ? 1 : 0,
        c.group,
        rec.contextType ?? "",
        c.type,
        rec.page ?? "",
        (c.keywords ?? []).join(","),
        iconId(c.icon),
        c.iconNode ? 1 : 0,
        CALLBACKS.filter((k) => typeof rec[k] === "function").join(","),
      ].join("\u0001");
    })
    .join("\u0002");
}

/**
 * Fork: wrap each command so its callbacks always run the latest render's version, read through
 * `latest`. The registry can then keep the same command objects until the signature changes.
 */
export function stabilizeCommands(
  commands: TPowerKCommandConfig[],
  latest: { current: Map<string, TPowerKCommandConfig> }
): TPowerKCommandConfig[] {
  return commands.map((command) => {
    const wrapped: Record<string, unknown> = { ...command };
    for (const key of CALLBACKS) {
      if (typeof wrapped[key] !== "function") continue;
      wrapped[key] = (...args: unknown[]) => {
        const current = (latest.current.get(command.id) ?? command) as Record<string, unknown>;
        const fn = current[key] as ((...a: unknown[]) => unknown) | undefined;
        return fn?.(...args);
      };
    }
    return wrapped as TPowerKCommandConfig;
  });
}
