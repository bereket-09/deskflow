/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { observer } from "mobx-react";
import { GanttPlanningContext } from "./planning-context";
import type { TGanttPlanning, TLinking, TPlanningController } from "./planning-context";

type Props = { controller: TPlanningController; children: ReactNode };

/** Planning state for one timeline, plus the drag-from-a-bar-edge gesture that creates dependencies. */
export const GanttPlanningProvider = observer(function GanttPlanningProvider(props: Props) {
  const { children, controller } = props;
  const [linking, setLinking] = useState<TLinking | null>(null);
  const linkRef = useRef(controller.link);
  linkRef.current = controller.link;

  const startLink = useCallback((blockId: string, side: "left" | "right", event: React.MouseEvent) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    const base = { from: blockId, side };
    setLinking({ ...base, x: event.clientX, y: event.clientY });
    const onMove = (e: MouseEvent) => setLinking({ ...base, x: e.clientX, y: e.clientY });
    const stop = () => {
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
      document.removeEventListener("keydown", onKey);
      setLinking(null);
    };
    const onUp = (e: MouseEvent) => {
      const el = document
        .elementFromPoint(e.clientX, e.clientY)
        ?.closest<HTMLElement>('[data-bar-id], [id^="gantt-block-"]');
      const target = el?.dataset.barId ?? el?.id.replace("gantt-block-", "");
      stop();
      if (!target || target === blockId) return;
      // dragging from a bar's finish edge means "this must finish first"; from its start edge, "this waits for that"
      void (side === "right" ? linkRef.current(blockId, target) : linkRef.current(target, blockId));
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") stop();
    };
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseup", onUp);
    document.addEventListener("keydown", onKey);
  }, []);

  useEffect(() => () => setLinking(null), []);

  return (
    // oxlint-disable-next-line react/jsx-no-constructed-context-values -- context value spreads a mobx controller whose fields mutate in place; memoizing would hide updates
    <GanttPlanningContext.Provider value={{ ...controller, linking, startLink } as TGanttPlanning}>
      {children}
    </GanttPlanningContext.Provider>
  );
});
