/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { useGanttPlanning } from "./planning-context";
import type { TRelation } from "./planning.service";

type Props = { relation: TRelation; x: number; y: number; onClose: () => void };

/** The small card that opens when an arrow is clicked: edit the lag, or remove the dependency. */
export function DependencyCard({ relation, x, y, onClose }: Props) {
  const planning = useGanttPlanning();
  const [lag, setLag] = useState(String(relation.lag_days));

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!(e.target as HTMLElement).closest("[data-dependency-card]")) onClose();
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [onClose]);

  if (!planning) return null;
  return (
    <div
      data-dependency-card
      className="shadow-sm pointer-events-auto absolute z-30 w-64 rounded-md border border-subtle bg-surface-1 p-3 text-13"
      style={{ left: x + 8, top: y + 8 }}
    >
      <div className="mb-2 text-12 text-secondary">Finish to start. The later item waits for the earlier one.</div>
      <label className="mb-3 flex items-center justify-between gap-2 text-secondary">
        Lag (days)
        <input
          type="number"
          min={-365}
          max={365}
          value={lag}
          disabled={!planning.canEdit}
          onChange={(e) => setLag(e.target.value)}
          onBlur={() => {
            const n = Math.trunc(Number(lag));
            if (Number.isFinite(n) && n !== relation.lag_days) void planning.setLag(relation, n);
          }}
          className="w-20 rounded-md border border-subtle bg-transparent px-2 py-1 text-right"
        />
      </label>
      {planning.canEdit && (
        <button
          type="button"
          onClick={() => {
            void planning.unlink(relation);
            onClose();
          }}
          className="w-full rounded-md border border-subtle px-2 py-1.5 text-left text-danger-primary hover:bg-layer-1"
        >
          Remove dependency
        </button>
      )}
    </div>
  );
}
