/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";
import type { TBacklogItem, TSprint } from "@/services/agile.service";

export type TSwimlane = "none" | "assignee" | "epic" | "parent";
export type TEstimation = "points" | "count" | "time";
export type TCardField = "type" | "key" | "epic" | "priority" | "estimate" | "assignee" | "age";

export const CARD_FIELDS: { key: TCardField; label: string }[] = [
  { key: "type", label: "Work type" },
  { key: "key", label: "Key" },
  { key: "epic", label: "Epic" },
  { key: "priority", label: "Priority" },
  { key: "estimate", label: "Estimate" },
  { key: "assignee", label: "Assignee" },
  { key: "age", label: "Days in column" },
];

export type TBoardColumn = {
  id: string;
  name: string;
  state_ids: string[];
  min: number | null;
  max: number | null;
};

export type TBoardState = {
  id: string;
  name: string;
  group: string;
  color: string;
};

export type TBoardConfig = {
  columns: TBoardColumn[];
  is_default: boolean;
  swimlane: TSwimlane;
  card_fields: TCardField[];
  estimation: TEstimation;
  states: TBoardState[];
  can_edit: boolean;
};

export type TBoardConfigInput = Partial<Pick<TBoardConfig, "columns" | "swimlane" | "card_fields" | "estimation">>;

export type TBoardEpic = {
  id: string;
  key: string | null;
  name: string;
  color: string;
};

export type TBoardParent = {
  id: string;
  key: string;
  name: string;
  type_id: string | null;
};

export type TBoardItem = TBacklogItem & {
  time_minutes: number | null;
  sprint_id: string;
  parent: TBoardParent | null;
  epic: TBoardEpic | null;
  updated_at: string;
  state_changed_at: string;
  days_in_column: number;
  flagged: boolean;
};

export type TBoardData = Omit<TBoardConfig, "can_edit"> & {
  sprints: TSprint[];
  selected: string[];
  items: TBoardItem[];
  server_time: string;
};

export type TTransitions = {
  enabled: boolean;
  transitions: Record<string, string[]>;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class BoardService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string, projectId: string) {
    return `/api/agile/workspaces/${slug}/projects/${projectId}`;
  }

  board(slug: string, projectId: string, sprint: string) {
    return unwrap<TBoardData>(this.get(`${this.base(slug, projectId)}/board/`, { params: { sprint } }));
  }

  config(slug: string, projectId: string) {
    return unwrap<TBoardConfig>(this.get(`${this.base(slug, projectId)}/board/config/`));
  }

  saveConfig(slug: string, projectId: string, data: TBoardConfigInput) {
    return unwrap<TBoardConfig>(this.put(`${this.base(slug, projectId)}/board/config/`, data));
  }

  /** Allowed state transitions. Resolves to null when the workflow API is not there or is off. */
  async transitions(slug: string, projectId: string): Promise<TTransitions | null> {
    try {
      const data = await unwrap<TTransitions>(
        this.get(`/api/workflows/workspaces/${slug}/projects/${projectId}/transitions/`)
      );
      return data?.enabled ? data : null;
    } catch {
      return null;
    }
  }
}

export const boardService = new BoardService();
