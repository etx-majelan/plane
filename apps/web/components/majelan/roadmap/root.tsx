/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { ModuleStatusIcon } from "@plane/blocks/icons";
import { useTranslation } from "@plane/i18n";
import type { IModule } from "@plane/types";
import { renderFormattedDate } from "@plane/utils";
// hooks
import { useProject } from "@/hooks/store/use-project";
// services
import { ModuleService } from "@/services/module.service";

const moduleService = new ModuleService();
const DAY_MS = 86_400_000;

const toDay = (date: string) => Math.floor(Date.parse(`${date.slice(0, 10)}T00:00:00Z`) / DAY_MS);

// Same formula as the module list's progress ring and the modules timeline (INFRA-118).
const getModuleProgress = (module: IModule) => {
  const scope = Math.max((module.total_issues ?? 0) - (module.cancelled_issues ?? 0), 0);
  return scope > 0 ? Math.floor((Math.min(module.completed_issues ?? 0, scope) * 100) / scope) : 0;
};

const ModuleLabel = observer(function ModuleLabel({
  workspaceSlug,
  module,
}: {
  workspaceSlug: string;
  module: IModule;
}) {
  const { getProjectIdentifierById } = useProject();

  return (
    <Link
      href={`/${workspaceSlug}/projects/${module.project_id}/modules/${module.id}/`}
      className="flex w-72 flex-shrink-0 items-center gap-2 truncate pr-3"
    >
      <span className="flex-shrink-0 text-caption-md-medium text-tertiary">
        {getProjectIdentifierById(module.project_id)}
      </span>
      <ModuleStatusIcon status={module.status ?? "backlog"} height="14px" width="14px" />
      <span className="flex-grow truncate text-body-xs-medium">{module.name}</span>
      <span className="flex-shrink-0 text-body-xs-regular text-secondary">{`${getModuleProgress(module)}%`}</span>
    </Link>
  );
});

export const WorkspaceRoadmap = observer(function WorkspaceRoadmap({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  const { data: modules } = useSWR(workspaceSlug ? `WORKSPACE_ROADMAP_MODULES_${workspaceSlug}` : null, () =>
    moduleService.getWorkspaceModules(workspaceSlug)
  );

  if (!modules) return null;
  if (modules.length === 0)
    return <p className="px-page-x py-6 text-body-sm-regular text-tertiary">{t("roadmap.empty")}</p>;

  // A module needs both dates to be placed; the others are listed apart.
  const dated = modules
    .filter((m) => m.start_date && m.target_date)
    // oxlint-disable-next-line unicorn/no-array-sort -- filter() already returned a copy
    .sort((a, b) => toDay(a.start_date!) - toDay(b.start_date!) || toDay(a.target_date!) - toDay(b.target_date!));
  const undated = modules.filter((m) => !m.start_date || !m.target_date);

  // Timeline from the first day of the earliest month to the last day of the latest one.
  const first = dated.length ? Math.min(...dated.map((m) => toDay(m.start_date!))) : 0;
  const last = dated.length ? Math.max(...dated.map((m) => toDay(m.target_date!))) : 0;
  const startDate = new Date(first * DAY_MS);
  const rangeStart = Date.UTC(startDate.getUTCFullYear(), startDate.getUTCMonth(), 1) / DAY_MS;
  const endDate = new Date(last * DAY_MS);
  const rangeEnd = Date.UTC(endDate.getUTCFullYear(), endDate.getUTCMonth() + 1, 1) / DAY_MS;
  const span = Math.max(rangeEnd - rangeStart, 1);
  const months: { day: number; label: string }[] = [];
  for (let d = new Date(rangeStart * DAY_MS); d.getTime() / DAY_MS < rangeEnd; d.setUTCMonth(d.getUTCMonth() + 1))
    months.push({
      day: d.getTime() / DAY_MS,
      label: d.toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" }),
    });
  const pct = (day: number) => `${((day - rangeStart) * 100) / span}%`;
  const today = Math.floor(Date.now() / DAY_MS);

  return (
    <div className="flex flex-col gap-6 overflow-auto px-page-x py-4">
      {dated.length > 0 && (
        <div className="flex flex-col">
          <div className="flex border-b border-subtle pb-1">
            <div className="w-72 flex-shrink-0" />
            <div className="relative h-5 flex-grow">
              {months.map((month) => (
                <span
                  key={month.day}
                  className="absolute border-l border-subtle pl-1 text-caption-md-regular whitespace-nowrap text-tertiary"
                  style={{ left: pct(month.day) }}
                >
                  {month.label}
                </span>
              ))}
            </div>
          </div>
          {dated.map((module) => {
            const start = toDay(module.start_date!);
            const end = toDay(module.target_date!) + 1;
            const progress = getModuleProgress(module);
            return (
              <div key={module.id} className="flex h-9 items-center border-b border-subtle">
                <ModuleLabel workspaceSlug={workspaceSlug} module={module} />
                <div className="relative h-full flex-grow">
                  {today >= rangeStart && today < rangeEnd && (
                    <div className="absolute inset-y-0 border-l border-accent-strong" style={{ left: pct(today) }} />
                  )}
                  <div
                    className="absolute top-2 h-5 overflow-hidden rounded bg-layer-3"
                    style={{ left: pct(start), width: `max(${((end - start) * 100) / span}%, 4px)` }}
                    title={`${module.name}: ${renderFormattedDate(module.start_date)} - ${renderFormattedDate(module.target_date)}, ${progress}%`}
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={progress}
                  >
                    <div className="h-full bg-success-primary" style={{ width: `${progress}%` }} />
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
      {undated.length > 0 && (
        <div className="flex flex-col gap-1">
          <h3 className="text-body-sm-semibold">{t("roadmap.undated")}</h3>
          <p className="text-body-xs-regular text-tertiary">{t("roadmap.undated_hint")}</p>
          {undated.map((module) => (
            <div key={module.id} className="flex h-8 items-center border-b border-subtle">
              <ModuleLabel workspaceSlug={workspaceSlug} module={module} />
            </div>
          ))}
        </div>
      )}
    </div>
  );
});
