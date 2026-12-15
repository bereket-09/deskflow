/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import { useProject } from "@/hooks/store/use-project";
import { supportService } from "@/services/support.service";
import { Card, SelectInput, errorText } from "../ui";

/** A customer can own several boards; the client portal home lists them with their tickets. */
export const CustomerBoards = observer(function CustomerBoards({
  slug,
  customerId,
}: {
  slug: string;
  customerId: string;
}) {
  const { joinedProjectIds, getProjectById } = useProject();
  const { data, mutate } = useSWR(["customer-boards", slug, customerId], () =>
    supportService.customerBoards(slug, customerId)
  );
  const [add, setAdd] = useState("");
  const linked = new Set(data?.map((b) => b.id));
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      setAdd("");
      await mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not change boards", message: errorText(err) });
    }
  };
  return (
    <Card title="Boards">
      <ul className="divide-y divide-subtle">
        {data?.map((b) => (
          <li key={b.id} className="flex items-center gap-3 py-1.5 text-13">
            <span className="font-mono w-14 text-12 text-tertiary">{b.identifier}</span>
            <Link
              href={`/${slug}/projects/${b.id}/issues/`}
              className="min-w-0 flex-1 truncate text-primary hover:underline"
            >
              {b.name}
            </Link>
            <button
              type="button"
              className="text-12 text-tertiary hover:text-primary"
              onClick={() => void run(() => supportService.removeCustomerBoard(slug, customerId, b.id))}
            >
              Remove
            </button>
          </li>
        ))}
        {data?.length === 0 && <li className="py-1.5 text-13 text-tertiary">No boards linked.</li>}
      </ul>
      <SelectInput
        className="mt-2 w-56"
        value={add}
        aria-label="Add board"
        onChange={(e) =>
          e.target.value && void run(() => supportService.addCustomerBoard(slug, customerId, e.target.value))
        }
      >
        <option value="">Add a board…</option>
        {joinedProjectIds
          .filter((id) => !linked.has(id))
          .map((id) => (
            <option key={id} value={id}>
              {getProjectById(id)?.name}
            </option>
          ))}
      </SelectInput>
    </Card>
  );
});
