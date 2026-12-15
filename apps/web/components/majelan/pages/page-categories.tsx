/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { runInAction } from "mobx";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { ChevronRightOutline, FolderOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { Select } from "@plane/blocks/select";
import { EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import { EUserPermissions } from "@plane/types";
import type { TPageFilterProps } from "@plane/types";
import { cn, getPageName } from "@plane/utils";
// components
import { FilterSubmenu } from "@/components/common/filters/filter-submenu";
import { RemovableChip } from "@/components/common/removable-chip";
import { LabelSelect } from "@/components/dropdowns/label/label-select";
// hooks
import { useLabel } from "@/hooks/store/use-label";
import { useUserPermissions } from "@/hooks/store/user";
// services
import { PageCategoryService, pageCategoriesKey } from "@/services/majelan/page-category.service";
import type { TPageCategory } from "@/services/majelan/page-category.service";
// store
import type { TPageInstance } from "@/store/pages/base-page";

const pageCategoryService = new PageCategoryService();
// The "No category" option: an empty value would read as no selection
const NONE_ID = "none";

const useRouteIds = () => {
  const { workspaceSlug, projectId } = useParams();
  return { workspaceSlug: workspaceSlug?.toString(), projectId: projectId?.toString() };
};

/** The project's categories with their pages, shared by the page header and the sidebar tree. */
const usePageCategories = (workspaceSlug: string | undefined, projectId: string | undefined) =>
  useSWR(workspaceSlug && projectId ? pageCategoriesKey(projectId) : null, () =>
    pageCategoryService.list(workspaceSlug!, projectId!)
  );

const usePageEditing = (workspaceSlug: string | undefined, projectId: string | undefined) => {
  const { allowPermissions } = useUserPermissions();
  const allowed = (roles: EUserPermissions[]) =>
    !!workspaceSlug && !!projectId && allowPermissions(roles, EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);
  return {
    canEdit: allowed([EUserPermissions.ADMIN, EUserPermissions.MEMBER]),
    canManage: allowed([EUserPermissions.ADMIN]),
  };
};

/** The page's category: members pick one, admins also create one from the search and delete the current one. */
export const PageCategoryControl = observer(function PageCategoryControl({ page }: { page: TPageInstance }) {
  const { t } = useTranslation();
  const { workspaceSlug, projectId } = useRouteIds();
  const { data: categories, mutate } = usePageCategories(workspaceSlug, projectId);
  const { canEdit, canManage } = usePageEditing(workspaceSlug, projectId);
  const [open, setOpen] = useState(false);

  if (!workspaceSlug || !projectId || !page.id || !categories) return null;
  const current = categories.find((category) => category.pages.some((item) => item.id === page.id)) ?? null;
  const none: TPageCategory = { id: NONE_ID, name: t("page_categories.none"), pages: [] };
  const failed = () => setToast({ type: "error", title: t("page_categories.update_failed") });

  const assign = async (categoryId: string | null) => {
    try {
      await pageCategoryService.setPageCategory(workspaceSlug, projectId, page.id!, categoryId);
    } catch {
      failed();
    }
    await mutate();
  };

  const create = async (name: string) => {
    try {
      const category = await pageCategoryService.create(workspaceSlug, projectId, name);
      setOpen(false);
      await assign(category.id);
    } catch {
      failed();
    }
  };

  const remove = async (category: TPageCategory) => {
    if (!window.confirm(t("page_categories.delete_confirm", { name: category.name }))) return;
    try {
      await pageCategoryService.remove(workspaceSlug, projectId, category.id);
    } catch {
      failed();
    }
    setOpen(false);
    await mutate();
  };

  return (
    <Select<TPageCategory>
      getValues={() => (current ? [none, ...categories] : categories)}
      value={current}
      onChange={(categoryId) => void assign(categoryId === NONE_ID ? null : categoryId)}
      getOptionValue={(category) => category.id}
      getOptionLabel={(category) => category.name}
      getOptionIcon={() => <FolderOutline className="size-4 shrink-0" />}
      placeholder={t("page_categories.label")}
      searchPlaceholder={t("page_categories.search")}
      emptyMessage={(query) =>
        canManage && query.trim() ? t("page_categories.create_hint", { name: query.trim() }) : t("common.none")
      }
      onSearchSubmit={canManage ? (query) => void create(query) : undefined}
      footer={
        canManage && current ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            stretch="auto"
            label={t("page_categories.delete", { name: current.name })}
            onClick={() => void remove(current)}
          />
        ) : undefined
      }
      open={open}
      onOpenChange={setOpen}
      disabled={!canEdit || page.is_locked || !!page.archived_at}
      pinSelected={false}
    >
      <Select.Trigger<TPageCategory>
        variant="pill-sm"
        prependIcon={<FolderOutline />}
        label={(selected) => selected[0]?.name ?? t("page_categories.label")}
      >
        {(selected) => <span className="truncate">{selected[0]?.name ?? t("page_categories.label")}</span>}
      </Select.Trigger>
    </Select>
  );
});

/** The page's tags: the project's labels, saved through the page's `labels` field. */
export const PageTagsControl = observer(function PageTagsControl({ page }: { page: TPageInstance }) {
  const { t } = useTranslation();
  const { workspaceSlug, projectId } = useRouteIds();
  const { canEdit } = usePageEditing(workspaceSlug, projectId);

  if (!workspaceSlug || !projectId || !page.id) return null;

  const update = async (labelIds: string[]) => {
    const previous = page.label_ids;
    runInAction(() => (page.label_ids = labelIds));
    try {
      await pageCategoryService.setPageLabels(workspaceSlug, projectId, page.id!, labelIds);
    } catch {
      runInAction(() => (page.label_ids = previous));
      setToast({ type: "error", title: t("page_categories.update_failed") });
    }
  };

  return (
    <LabelSelect
      projectId={projectId}
      value={page.label_ids ?? []}
      onChange={(labelIds) => void update(labelIds)}
      variant="pill-sm"
      placeholder={t("common.labels")}
      disabled={!canEdit || page.is_locked || !!page.archived_at}
    />
  );
});

/** Labels row of the Pages list's filters menu (a page matches when it carries one of them). */
export const PageTagFilterSubmenu = observer(function PageTagFilterSubmenu(props: {
  filters: TPageFilterProps | undefined;
  onToggle: (labelId: string) => void;
}) {
  const { t } = useTranslation();
  const { workspaceSlug, projectId } = useRouteIds();
  const { getProjectLabels, fetchProjectLabels } = useLabel();
  const labels = projectId ? getProjectLabels(projectId) : undefined;

  useSWR(workspaceSlug && projectId && !labels ? `MX_PAGE_TAG_FILTER_${projectId}` : null, () =>
    fetchProjectLabels(workspaceSlug!, projectId!)
  );

  if (!labels?.length) return null;
  return (
    <FilterSubmenu
      label={t("common.labels")}
      options={labels.map((label) => ({ value: label.id, label: label.name }))}
      appliedFilters={props.filters?.labels}
      onToggle={props.onToggle}
      searchable
    />
  );
});

/** Chips of the applied label filter. */
export const AppliedPageTagFilters = observer(function AppliedPageTagFilters(props: {
  values: string[];
  editable: boolean | undefined;
  handleRemove: (value: string) => void;
}) {
  const { getLabelById } = useLabel();
  return (
    <>
      {props.values.map((value) => {
        const label = getLabelById(value)?.name;
        if (!label) return null;
        return (
          <RemovableChip
            key={value}
            variant="soft"
            label={label}
            ariaLabel={label}
            onRemove={props.editable ? () => props.handleRemove(value) : undefined}
          />
        );
      })}
    </>
  );
});

/** Under Pages in the sidebar: each category holding pages, opened on click, with its pages. */
export function PageCategoryTree(props: { workspaceSlug: string; projectId: string }) {
  const { workspaceSlug, projectId } = props;
  const { pageId } = useParams();
  const { data: categories } = usePageCategories(workspaceSlug, projectId);
  const [openIds, setOpenIds] = useState<Set<string>>(new Set());

  const filled = (categories ?? []).filter((category) => category.pages.length > 0);
  if (filled.length === 0) return null;

  const toggle = (categoryId: string) =>
    setOpenIds((ids) => {
      const next = new Set(ids);
      if (!next.delete(categoryId)) next.add(categoryId);
      return next;
    });

  return (
    <ul className="flex flex-col pl-6">
      {filled.map((category) => {
        const isOpen = openIds.has(category.id);
        return (
          <li key={category.id}>
            <button
              type="button"
              className="flex w-full items-center gap-1.5 rounded-md px-2 py-1 text-left text-body-xs-regular text-secondary hover:bg-layer-transparent-hover"
              aria-expanded={isOpen}
              onClick={() => toggle(category.id)}
            >
              <ChevronRightOutline className={cn("size-3 shrink-0 transition-transform", { "rotate-90": isOpen })} />
              <FolderOutline className="size-3.5 shrink-0" />
              <span className="truncate">{category.name}</span>
            </button>
            {isOpen && (
              <ul className="flex flex-col pl-5">
                {category.pages.map((page) => (
                  <li key={page.id}>
                    <Link
                      href={`/${workspaceSlug}/projects/${projectId}/pages/${page.id}`}
                      aria-current={pageId === page.id ? "page" : undefined}
                      className={cn(
                        "block truncate rounded-md px-2 py-1 text-body-xs-regular text-tertiary hover:bg-layer-transparent-hover",
                        { "text-primary": pageId === page.id }
                      )}
                    >
                      {getPageName(page.name)}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ul>
  );
}
