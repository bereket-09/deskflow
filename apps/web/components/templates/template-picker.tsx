/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { cn } from "@plane/utils";
import type { TWorkItemTemplate } from "@/services/templates.service";
import { templatesService } from "@/services/templates.service";
import { setPendingTemplate } from "./pending";

type Props = {
  workspaceSlug: string;
  projectId: string | null | undefined;
  onApply: (template: TWorkItemTemplate) => void;
};

/** "Template" button in the create work item modal. Only shows when the project has templates. */
export function WorkItemTemplatePicker({ workspaceSlug, projectId, onApply }: Props) {
  const { data } = useSWR(
    workspaceSlug && projectId ? ["work-item-templates", workspaceSlug, projectId] : null,
    () => templatesService.listWorkItemTemplates(workspaceSlug, projectId as string),
    { revalidateOnFocus: false, dedupingInterval: 30_000 }
  );
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setPicked(null);
    setPendingTemplate(null);
  }, [projectId]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  useEffect(() => () => setPendingTemplate(null), []);

  if (!data || data.length === 0) return null;
  const current = data.find((t) => t.id === picked);
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex h-6 items-center gap-1 rounded-sm px-2 text-12 text-secondary hover:bg-layer-transparent-hover"
      >
        {current ? `Template: ${current.name}` : "Use template"}
      </button>
      {open && (
        <div className="shadow-lg absolute left-0 z-30 mt-1 w-64 rounded-md border border-subtle bg-surface-1 py-1">
          {current && (
            <button
              type="button"
              className="w-full px-3 py-1.5 text-left text-12 text-tertiary hover:bg-layer-transparent-hover"
              onClick={() => {
                setPicked(null);
                setPendingTemplate(null);
                setOpen(false);
              }}
            >
              No template
            </button>
          )}
          {data.map((t) => (
            <button
              key={t.id}
              type="button"
              className={cn(
                "flex w-full flex-col px-3 py-1.5 text-left hover:bg-layer-transparent-hover",
                t.id === picked && "bg-layer-transparent-hover"
              )}
              onClick={() => {
                setPicked(t.id);
                setPendingTemplate(t.id);
                onApply(t);
                setOpen(false);
              }}
            >
              <span className="text-13 text-primary">{t.name}</span>
              {t.description && <span className="truncate text-11 text-tertiary">{t.description}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
