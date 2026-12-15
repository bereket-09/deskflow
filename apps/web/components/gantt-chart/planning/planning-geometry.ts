/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** Path of a finish-to-start arrow from the right edge of one bar to the left edge of another. */
export function arrowPath(x1: number, y1: number, x2: number, y2: number, rowHeight: number): string {
  const out = 10;
  if (x2 - x1 >= out * 2) return `M${x1},${y1} H${x1 + out} V${y2} H${x2}`;
  // successor starts before the predecessor ends: go round through the gap beside the target row
  const lane = y2 > y1 ? y2 - rowHeight / 2 : y2 + rowHeight / 2;
  return `M${x1},${y1} H${x1 + out} V${lane} H${x2 - out} V${y2} H${x2}`;
}

/** An arrow is "in conflict" when the successor starts on or before the day its predecessor ends plus lag. */
export function isConflict(predTarget: string | undefined | null, succStart: string | undefined | null, lag: number) {
  if (!predTarget || !succStart) return false;
  const day = 86_400_000;
  const needed = Date.parse(`${predTarget}T00:00:00Z`) + (1 + lag) * day;
  return Date.parse(`${succStart}T00:00:00Z`) < needed;
}
