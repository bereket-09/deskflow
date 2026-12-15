/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { addDays } from "date-fns";
import { observer } from "mobx-react";
import { AddOutline } from "@makeplane/propel/icons";
// ui
import { Tooltip } from "@makeplane/propel/components/tooltip";
import { setToast } from "@plane/blocks/toast";
import type { IBlockUpdateData, IGanttBlock } from "@plane/types";
// helpers
import { renderFormattedDate, renderFormattedPayloadDate } from "@plane/utils";
// hooks
import { usePlatformOS } from "@/hooks/use-platform-os";
import { useTimeLineChartStore } from "@/hooks/use-timeline-chart";
//

type Props = {
  block: IGanttBlock;
  blockUpdateHandler: (block: any, payload: IBlockUpdateData) => void;
};

export const ChartAddBlock = observer(function ChartAddBlock(props: Props) {
  const { block, blockUpdateHandler } = props;
  // states
  const [isButtonVisible, setIsButtonVisible] = useState(false);
  // x of the "+" button's centre in the row; kept still while the pointer is near it so it can be aimed at
  const [anchorX, setAnchorX] = useState<number | null>(null);
  // refs
  const containerRef = useRef<HTMLDivElement>(null);
  // hooks
  const { isMobile } = usePlatformOS();
  // chart hook
  const { currentViewData, currentView } = useTimeLineChartStore();

  const dayWidth = currentViewData?.data.dayWidth ?? 1;
  const column = anchorX === null ? 0 : Math.floor(anchorX / dayWidth);
  const buttonStartDate = currentViewData ? addDays(currentViewData.data.startDate, column) : null;

  // fork: the click must land on the "+" itself, and it can be taken back
  const handleButtonClick = () => {
    if (!currentViewData || !buttonStartDate) return;

    const numberOfDays = currentView === "quarter" ? 7 : 1;
    const startDate = buttonStartDate;
    const endDate = addDays(startDate, numberOfDays);

    blockUpdateHandler(block.data, {
      start_date: renderFormattedPayloadDate(startDate) ?? undefined,
      target_date: renderFormattedPayloadDate(endDate) ?? undefined,
      meta: block.meta,
    });
    setIsButtonVisible(false);
    setToast({
      type: "success",
      title: "Dates added",
      message: `${renderFormattedDate(startDate)} to ${renderFormattedDate(endDate)}.`,
      actionItems: [
        {
          label: "Undo",
          onClick: () =>
            blockUpdateHandler(block.data, {
              start_date: null,
              target_date: null,
              meta: block.meta,
            } as unknown as IBlockUpdateData),
        },
      ],
    });
  };

  useEffect(() => {
    const container = containerRef.current;

    if (!container) return;

    const handleMouseMove = (e: MouseEvent) => {
      const x = e.offsetX;
      // a pointer that is already close to the button never drags it along
      setAnchorX((prev) => (prev !== null && Math.abs(x - prev) < 72 ? prev : x + 36));
    };

    container.addEventListener("mousemove", handleMouseMove);

    return () => {
      container?.removeEventListener("mousemove", handleMouseMove);
    };
  }, []);

  return (
    <div
      className="relative h-full w-full"
      onMouseEnter={() => setIsButtonVisible(true)}
      onMouseLeave={() => {
        setIsButtonVisible(false);
        setAnchorX(null);
      }}
    >
      <div ref={containerRef} className="h-full w-full" />
      {isButtonVisible && anchorX !== null && (
        <Tooltip label={renderFormattedDate(buttonStartDate) ?? ""} disabled={isMobile}>
          <button
            type="button"
            aria-label="Add dates"
            className="absolute top-1/2 grid h-8 w-8 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-sm border border-strong bg-layer-1 p-1.5 text-secondary hover:text-primary"
            style={{ marginLeft: `${column * dayWidth + dayWidth / 2}px` }}
            onClick={handleButtonClick}
          >
            <AddOutline className="h-3.5 w-3.5" />
          </button>
        </Tooltip>
      )}
    </div>
  );
});
