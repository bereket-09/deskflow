/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback } from "react";
import useSWR from "swr";
import { workflowsService } from "@/services/workflows.service";

/**
 * The state moves the current user may make in a project.
 * `canMove(from, to)` is true when the workflow is off, when the state is unchanged, or when the move is allowed.
 * Item-level rules (assignee, estimate, ...) are still checked by the server when the move is made.
 */
export function useAllowedTransitions(workspaceSlug: string | undefined, projectId: string | undefined) {
  const { data, isLoading, mutate } = useSWR(
    workspaceSlug && projectId ? ["workflow-transitions", workspaceSlug, projectId] : null,
    () => workflowsService.getTransitionMap(workspaceSlug as string, projectId as string),
    { revalidateOnFocus: false, dedupingInterval: 30_000 }
  );

  const enabled = !!data?.enabled;

  const allowedTargets = useCallback(
    (fromStateId: string | null | undefined): string[] | null =>
      enabled && fromStateId ? (data?.transitions[fromStateId] ?? []) : null,
    [data, enabled]
  );

  const canMove = useCallback(
    (fromStateId: string | null | undefined, toStateId: string): boolean => {
      if (!enabled || !fromStateId || fromStateId === toStateId) return true;
      return (data?.transitions[fromStateId] ?? []).includes(toStateId);
    },
    [data, enabled]
  );

  /** True when moving from one state to the other asks the approvers instead of moving the item. */
  const needsApproval = useCallback(
    (fromStateId: string | null | undefined, toStateId: string): boolean =>
      enabled && !!fromStateId && (data?.needs_approval?.[fromStateId] ?? []).includes(toStateId),
    [data, enabled]
  );

  return {
    needsApproval,
    enabled,
    isLoading,
    allowedTargets,
    canMove,
    transitions: data?.transitions ?? {},
    mutate,
  };
}
