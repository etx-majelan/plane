/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import useSWR from "swr";
// plane imports
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TPage, TPageFilterProps } from "@plane/types";
// components
import { FilterSubmenu } from "@/components/common/filters/filter-submenu";
import { RemovableChip } from "@/components/common/removable-chip";
import { ModuleSelect } from "@/components/dropdowns/module/module-select";
import { getEpicsProgressKey } from "@/components/majelan/epics/keys";
// hooks
import { EPageStoreType, usePageStore } from "@/hooks/store";
import { useModule } from "@/hooks/store/use-module";
import { useProject } from "@/hooks/store/use-project";
// services
import { EpicService } from "@/services/majelan/epic.service";
import { PageStatusService } from "@/services/majelan/page-status.service";

const epicService = new EpicService();
const pageStatusService = new PageStatusService();

type TPageTieKey = "modules" | "epics";
export const PAGE_TIE_FILTERS = new Set<string>(["modules", "epics"]);

const useProjectEpics = (workspaceSlug: string | undefined, projectId: string | undefined) => {
  const { data } = useSWR(
    workspaceSlug && projectId ? getEpicsProgressKey(workspaceSlug, projectId) : null,
    // a project without epics answers an error: offer no epic then
    () => epicService.listWithProgress(workspaceSlug!, projectId!).catch(() => []),
    { revalidateOnFocus: false }
  );
  return data ?? [];
};

const useRouteIds = () => {
  const { workspaceSlug, projectId } = useParams();
  return { workspaceSlug: workspaceSlug?.toString(), projectId: projectId?.toString() };
};

/** Loads what the module and epic filters of the Pages list read: the modules' links and the epics' pages. */
export const usePageTieData = (filters: TPageFilterProps | undefined) => {
  const { workspaceSlug, projectId } = useRouteIds();
  const { fetchModuleDetails } = useModule();
  const { setEpicPageIds } = usePageStore(EPageStoreType.PROJECT);
  const modules = filters?.modules ?? [];
  const epics = filters?.epics ?? [];

  useSWR(
    workspaceSlug && projectId && modules.length > 0 ? `PAGE_TIE_MODULES_${projectId}_${modules.join(",")}` : null,
    () => Promise.all(modules.map((moduleId) => fetchModuleDetails(workspaceSlug!, projectId!, moduleId)))
  );
  useSWR(workspaceSlug && projectId && epics.length > 0 ? `PAGE_TIE_EPICS_${projectId}_${epics.join(",")}` : null, () =>
    Promise.all(
      epics.map(async (epicId) => {
        const pages = await pageStatusService.getWorkItemPages(workspaceSlug!, projectId!, epicId);
        setEpicPageIds(
          epicId,
          pages.map((page) => page.id)
        );
      })
    )
  );
};

type TSubmenusProps = {
  filters: TPageFilterProps | undefined;
  onToggle: (key: TPageTieKey, value: string) => void;
};

/** Module and Epic rows of the Pages list's filters menu. */
export const PageTieFilterSubmenus = observer(function PageTieFilterSubmenus(props: TSubmenusProps) {
  const { filters, onToggle } = props;
  const { t } = useTranslation();
  const { workspaceSlug, projectId } = useRouteIds();
  const { getProjectModuleIds, getModuleById, fetchModules } = useModule();
  const { getProjectIdentifierById } = useProject();
  const epics = useProjectEpics(workspaceSlug, projectId);
  const moduleIds = projectId ? getProjectModuleIds(projectId) : null;

  useSWR(workspaceSlug && projectId && !moduleIds ? `PAGE_TIE_MODULE_LIST_${projectId}` : null, () =>
    fetchModules(workspaceSlug!, projectId!)
  );

  const moduleOptions = (moduleIds ?? []).flatMap((moduleId) => {
    const module = getModuleById(moduleId);
    return module ? [{ value: module.id, label: module.name }] : [];
  });
  const epicOptions = epics.map((epic) => ({
    value: epic.id,
    label: `${getProjectIdentifierById(epic.project) ?? ""}-${epic.sequence_id} ${epic.name}`,
  }));

  return (
    <>
      {moduleOptions.length > 0 && (
        <FilterSubmenu
          label={t("common.module")}
          options={moduleOptions}
          appliedFilters={filters?.modules}
          onToggle={(value) => onToggle("modules", value)}
          searchable
        />
      )}
      {epicOptions.length > 0 && (
        <FilterSubmenu
          label={t("common.epic")}
          options={epicOptions}
          appliedFilters={filters?.epics}
          onToggle={(value) => onToggle("epics", value)}
          searchable
        />
      )}
    </>
  );
});

type TAppliedProps = {
  filterKey: string;
  values: string[];
  editable: boolean | undefined;
  handleRemove: (value: string) => void;
};

/** Chips of the applied module and epic filters. */
export const AppliedPageTieFilters = observer(function AppliedPageTieFilters(props: TAppliedProps) {
  const { filterKey, values, editable, handleRemove } = props;
  const { workspaceSlug, projectId } = useRouteIds();
  const { getModuleById } = useModule();
  const epics = useProjectEpics(filterKey === "epics" ? workspaceSlug : undefined, projectId);

  return (
    <>
      {values.map((value) => {
        const label =
          filterKey === "modules" ? getModuleById(value)?.name : epics.find((epic) => epic.id === value)?.name;
        if (!label) return null;
        return (
          <RemovableChip
            key={value}
            variant="soft"
            label={label}
            ariaLabel={label}
            onRemove={editable ? () => handleRemove(value) : undefined}
          />
        );
      })}
    </>
  );
});

type TModuleFieldProps = {
  moduleId: string | null;
  onChange: (moduleId: string | null) => void;
};

/** Optional module of the page creation form. */
export function PageModuleField(props: TModuleFieldProps) {
  const { moduleId, onChange } = props;
  const { t } = useTranslation();
  const { projectId } = useRouteIds();
  return (
    <ModuleSelect
      projectId={projectId}
      value={moduleId}
      onChange={onChange}
      variant="pill-md"
      placeholder={t("common.module")}
    />
  );
}

/** Ties a new page to a module the way pages are tied today: a module link to the page's URL. */
export const useLinkPageToModule = () => {
  const { t } = useTranslation();
  const { createModuleLink } = useModule();
  return async (workspaceSlug: string, projectId: string, moduleId: string, page: TPage) => {
    const url = `${window.location.origin}/${workspaceSlug}/projects/${projectId}/pages/${page.id}/`;
    try {
      await createModuleLink(workspaceSlug, projectId, moduleId, { title: page.name || "Untitled", url });
    } catch {
      setToast({ type: "error", title: t("page_ties.link_failed") });
    }
  };
};
