/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { observer } from "mobx-react";
import {
  CheckSquareOutline,
  CyclesOutline,
  MultiTagOutline,
  PropertiesOutline,
  RecurringWorkItemsOutline,
  ReleaseTagOutline,
  TimeTrackingOutline,
  UserOutline,
} from "@makeplane/propel/icons";
import { renderFormattedDate } from "@plane/utils";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
// local imports
import { IssueActivityBlockComponent } from "./";

/** Fields the fork records in history besides Plane's own. */
export const FORK_ACTIVITY_FIELDS = [
  "work_type",
  "release",
  "affects_version",
  "component",
  "sprint",
  "resolution",
  "environment",
  "reporter",
  "custom_field",
  "original_estimate",
  "remaining_estimate",
  "checklist",
  "worklog",
  "recurring",
  "approval",
];

const LABELS: Record<string, string> = {
  work_type: "Work type",
  release: "Fix version",
  affects_version: "Affects version",
  component: "Component",
  sprint: "Sprint",
  resolution: "Resolution",
  environment: "Environment",
  reporter: "Reporter",
  original_estimate: "Original estimate",
  remaining_estimate: "Remaining estimate",
};

type TWorklogValue = { time?: string; started_at?: string | null; description?: string; remaining?: string | null };

/** Work log rows keep a small JSON payload; older or plain text values still read fine. */
const parseWorklog = (raw: string | null | undefined): TWorklogValue => {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as TWorklogValue;
    return parsed && typeof parsed === "object" ? parsed : { time: String(raw) };
  } catch {
    return { time: raw };
  }
};

const truncate = (text: string, max = 80) => (text.length > max ? `${text.slice(0, max).trimEnd()}…` : text);
const strip = (html: string) =>
  html
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ")
    .trim();

const Value = ({ children }: { children: ReactNode }) => <span className="font-medium text-primary">{children}</span>;

type Props = { activityId: string; ends: "top" | "bottom" | undefined };

export const IssueForkFieldActivity = observer(function IssueForkFieldActivity(props: Props) {
  const { activityId, ends } = props;
  const {
    activity: { getActivityById },
  } = useIssueDetail();
  const activity = getActivityById(activityId);
  if (!activity) return <></>;

  const field = activity.field ?? "";
  const oldValue = activity.old_value ?? "";
  const newValue = activity.new_value ?? "";
  const iconClass = "h-3.5 w-3.5 text-secondary";
  let icon: ReactNode = <PropertiesOutline className={iconClass} aria-hidden="true" />;
  let body: ReactNode = null;

  if (field === "worklog") {
    icon = <TimeTrackingOutline className={iconClass} aria-hidden="true" />;
    const next = parseWorklog(newValue);
    const previous = parseWorklog(oldValue);
    if (activity.verb === "created") {
      body = (
        <>
          logged <Value>{next.time}</Value>
          {next.started_at && <> on {renderFormattedDate(next.started_at)}</>}
          {next.description && <> — “{truncate(next.description)}”</>}
          {next.remaining && <span className="text-tertiary"> · remaining {next.remaining}</span>}
        </>
      );
    } else if (activity.verb === "deleted") {
      body = (
        <>
          deleted a work log of <Value>{previous.time}</Value>
          {previous.started_at && <> from {renderFormattedDate(previous.started_at)}</>}
        </>
      );
    } else {
      body = (
        <>
          changed a work log
          {previous.time !== next.time && (
            <>
              {" "}
              from <Value>{previous.time}</Value> to <Value>{next.time}</Value>
            </>
          )}
          {next.started_at && <> on {renderFormattedDate(next.started_at)}</>}
          {next.remaining && <span className="text-tertiary"> · remaining {next.remaining}</span>}
        </>
      );
    }
  } else if (field === "checklist") {
    icon = <CheckSquareOutline className={iconClass} aria-hidden="true" />;
    const checked = newValue.startsWith("Checked: ");
    const unchecked = newValue.startsWith("Unchecked: ");
    if (activity.verb === "created") {
      body = (
        <>
          added <Value>“{newValue}”</Value> to the checklist
        </>
      );
    } else if (activity.verb === "deleted") {
      body = (
        <>
          removed <Value>“{oldValue}”</Value> from the checklist
        </>
      );
    } else if (checked || unchecked) {
      body = (
        <>
          {checked ? "checked" : "unchecked"} <Value>“{newValue.replace(/^(Checked|Unchecked): /, "")}”</Value> in the
          checklist
        </>
      );
    } else {
      body = <>updated the checklist</>;
    }
  } else if (field === "recurring") {
    icon = <RecurringWorkItemsOutline className={iconClass} aria-hidden="true" />;
    body = (
      <>
        created by recurring rule <Value>{newValue}</Value>
      </>
    );
  } else if (field === "approval") {
    icon = <CheckSquareOutline className={iconClass} aria-hidden="true" />;
    body = <>{activity.comment || "updated an approval"}</>;
  } else if (field === "sprint") {
    icon = <CyclesOutline className={iconClass} aria-hidden="true" />;
    body =
      activity.verb === "deleted" ? (
        <>
          removed this work item from <Value>{oldValue}</Value>
        </>
      ) : (
        <>
          {activity.verb === "created" ? "added to" : "moved to"} <Value>{newValue}</Value>
          {oldValue && <span className="text-tertiary"> (from {oldValue})</span>}
        </>
      );
  } else {
    const label = field === "custom_field" ? activity.comment || "Custom field" : (LABELS[field] ?? field);
    const lower = field === "component" ? label.toLowerCase() : label;
    const clean = (value: string) => truncate(field === "environment" ? strip(value) : value);
    if (field === "reporter") icon = <UserOutline className={iconClass} aria-hidden="true" />;
    else if (field === "release" || field === "affects_version")
      icon = <ReleaseTagOutline className={iconClass} aria-hidden="true" />;
    else if (field === "component") icon = <MultiTagOutline className={iconClass} aria-hidden="true" />;
    else if (field === "original_estimate" || field === "remaining_estimate")
      icon = <TimeTrackingOutline className={iconClass} aria-hidden="true" />;

    if (activity.verb === "created") {
      body = (
        <>
          added {lower} <Value>{clean(newValue)}</Value>
        </>
      );
    } else if (activity.verb === "deleted") {
      body = (
        <>
          removed {lower} <Value>{clean(oldValue)}</Value>
        </>
      );
    } else {
      body = (
        <>
          changed {lower} from <Value>{oldValue ? clean(oldValue) : "None"}</Value> to{" "}
          <Value>{newValue ? clean(newValue) : "None"}</Value>
        </>
      );
    }
  }

  return (
    <IssueActivityBlockComponent icon={icon} activityId={activityId} ends={ends}>
      <span>{body}</span>
    </IssueActivityBlockComponent>
  );
});
