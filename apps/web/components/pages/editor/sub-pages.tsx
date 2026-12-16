/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// fork: nested pages - the sub-pages of a page, with a control to add one
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
import { Logo } from "@plane/blocks/emoji-icon-picker";
import { AddOutline, PagesOutline } from "@makeplane/propel/icons";
import { getPageName } from "@plane/utils";
// hooks
import type { EPageStoreType } from "@/hooks/store";
import { usePage, usePageStore } from "@/hooks/store";
import { useAddSubPage } from "@/hooks/use-add-sub-page";
// store types
import type { TPageInstance } from "@/store/pages/base-page";

type TSubPageLinkProps = {
  pageId: string;
  storeType: EPageStoreType;
};

const SubPageLink = observer(function SubPageLink({ pageId, storeType }: TSubPageLinkProps) {
  const subPage = usePage({ pageId, storeType });
  if (!subPage) return null;
  return (
    <Link
      href={subPage.getRedirectionLink()}
      className="flex max-w-60 items-center gap-1.5 rounded-md border border-subtle px-2 py-1 text-body-xs-medium text-secondary hover:bg-layer-1"
    >
      {subPage.logo_props?.in_use ? (
        <Logo logo={subPage.logo_props} size={14} type="lucide" />
      ) : (
        <PagesOutline className="size-3.5 shrink-0 text-tertiary" />
      )}
      <span className="truncate">{getPageName(subPage.name)}</span>
    </Link>
  );
});

type Props = {
  page: TPageInstance;
  projectId: string;
  storeType: EPageStoreType;
  workspaceSlug: string;
};

export const PageSubPages = observer(function PageSubPages(props: Props) {
  const { page, projectId, storeType, workspaceSlug } = props;
  const { fetchSubPages, getSubPageIds } = usePageStore(storeType);
  const { addSubPage, isCreating } = useAddSubPage(page, storeType);
  const pageId = page.id;
  // load the sub-pages (also refreshes when the count changes)
  useSWR(
    pageId ? `PAGE_SUB_PAGES_${pageId}` : null,
    pageId ? () => fetchSubPages(workspaceSlug, projectId, pageId) : null,
    { revalidateOnFocus: false }
  );
  if (!pageId) return null;
  const subPageIds = getSubPageIds(pageId);
  const canAdd = page.isContentEditable;
  if (subPageIds.length === 0 && !canAdd) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 pb-2">
      {subPageIds.length > 0 && <span className="text-caption-sm-medium text-tertiary">Sub-pages</span>}
      {subPageIds.map((id) => (
        <SubPageLink key={id} pageId={id} storeType={storeType} />
      ))}
      {canAdd && (
        <button
          type="button"
          className="flex items-center gap-1 rounded-md px-2 py-1 text-body-xs-medium text-tertiary hover:bg-layer-1 hover:text-secondary disabled:opacity-60"
          disabled={isCreating}
          onClick={addSubPage}
        >
          <AddOutline className="size-3.5" />
          Add sub-page
        </button>
      )}
    </div>
  );
});
