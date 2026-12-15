/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel, PROJECT_AUTOMATION_MONTHS } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
// components
import { GITHUB_AUTOMATION_EVENTS } from "@/components/majelan/github/project-settings";
import { PAGE_STATUSES } from "@/components/majelan/pages/status-control";
import { OptionSelect, StateMappingList } from "@/components/majelan/state-mapping-list";
import { useWorkspaceStates } from "@/components/majelan/workspace-states";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import type {
  TWorkspaceAutomations,
  TWorkspaceAutomationValues,
} from "@/services/majelan/workspace-automations.service";
import { WorkspaceAutomationsService } from "@/services/majelan/workspace-automations.service";

const service = new WorkspaceAutomationsService();
const MONTHS = [0, ...PROJECT_AUTOMATION_MONTHS.map((month) => month.value)];
const OFF: TWorkspaceAutomationValues = { archive_in: 0, close_in: 0, close_state: null };
const noChange = <K extends string>(keys: readonly K[]) =>
  Object.fromEntries(keys.map((key) => [key, null])) as Record<K, string | null>;

export const useWorkspaceAutomations = (workspaceSlug: string) =>
  useSWR(`MAJELAN_WORKSPACE_AUTOMATIONS_${workspaceSlug}`, () => service.retrieve(workspaceSlug));

type TMonthOption = { id: string; label: string };

const row = (title: string, description: string, control: ReactNode) => (
  <li className="flex items-center justify-between gap-4 py-3">
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="text-body-sm-medium text-primary">{title}</span>
      <span className="text-body-xs-regular text-tertiary">{description}</span>
    </div>
    <div className="shrink-0">{control}</div>
  </li>
);

/** The GitHub and page-status mappings and auto-archive/auto-close that every project of the workspace follows. */
export const WorkspaceAutomations = observer(function WorkspaceAutomations({
  workspaceSlug,
}: {
  workspaceSlug: string;
}) {
  const { t } = useTranslation();
  const { allowPermissions } = useUserPermissions();
  const { data: settings, mutate } = useWorkspaceAutomations(workspaceSlug);
  const { data: states } = useWorkspaceStates(workspaceSlug);
  const isEditable = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);

  if (!settings || !states) return null;

  const update = (data: Partial<TWorkspaceAutomations>) =>
    mutate(service.update(workspaceSlug, data), {
      optimisticData: { ...settings, ...data },
      rollbackOnError: true,
      revalidate: true,
    }).catch((err: TMajelanServiceError) =>
      setToast({ type: "error", title: t("common.error.label"), message: err?.error ?? t("error") })
    );

  const heading = (
    <SettingsHeading
      title={t("project_settings.automations.heading")}
      description={t("workspace_settings.automations.description")}
    />
  );
  if (!settings.available)
    return (
      <>
        {heading}
        <p className="mt-6 text-body-sm-regular text-tertiary">
          {t("workspace_settings.automations.needs_states")}{" "}
          <Link href={`/${workspaceSlug}/settings/states`} className="text-accent-primary hover:underline">
            {t("workspace_settings.states.open_settings")}
          </Link>
        </p>
      </>
    );

  const values = settings.automations ?? OFF;
  const cancelled = states.filter((state) => state.group === "cancelled");
  const notSet = <p className="text-body-sm-regular text-tertiary">{t("workspace_settings.automations.not_set")}</p>;
  const monthOptions: TMonthOption[] = MONTHS.map((month) => ({
    id: String(month),
    label: month
      ? t("workspace_projects.common.months_count", { months: month })
      : t("workspace_settings.automations.off"),
  }));
  const monthSelect = (field: "archive_in" | "close_in") => (
    <Select<TMonthOption>
      getValues={() => monthOptions}
      value={monthOptions.find((option) => option.id === String(values[field])) ?? null}
      onChange={(id) => void update({ automations: { ...values, [field]: Number(id) } })}
      getOptionValue={(option) => option.id}
      getOptionLabel={(option) => option.label}
      showSearch={false}
      pinSelected={false}
      disabled={!isEditable}
    >
      <Select.Trigger variant="select-md" disabled={!isEditable}>
        <Select.Value />
      </Select.Trigger>
    </Select>
  );

  return (
    <>
      {heading}
      <div className="mt-6 flex flex-col gap-8">
        <div className="flex flex-col gap-3">
          <SettingsHeading
            variant="h5"
            title={t("project_settings.github.state_mapping.title")}
            description={t("project_settings.github.state_mapping.description")}
          />
          {!settings.github_state_mapping && notSet}
          <StateMappingList
            options={states}
            disabled={!isEditable}
            keys={GITHUB_AUTOMATION_EVENTS}
            mapping={settings.github_state_mapping ?? noChange(GITHUB_AUTOMATION_EVENTS)}
            onChange={(mapping) => void update({ github_state_mapping: mapping })}
            label={(event) => t(`project_settings.github.events.${event}.label`)}
            hint={(event) => t(`project_settings.github.events.${event}.hint`)}
            noChangeLabel={t("project_settings.github.no_change")}
          />
        </div>
        <div className="flex flex-col gap-3">
          <SettingsHeading
            variant="h5"
            title={t("workspace_settings.automations.page_status.title")}
            description={t("workspace_settings.automations.page_status.description")}
          />
          {!settings.page_status_mapping && notSet}
          <StateMappingList
            options={states}
            disabled={!isEditable}
            keys={PAGE_STATUSES}
            mapping={settings.page_status_mapping ?? noChange(PAGE_STATUSES)}
            onChange={(mapping) => void update({ page_status_mapping: mapping })}
            label={(status) => t(`page_status.${status}`)}
            hint={(status) => t(`project_settings.page_status.hints.${status}`)}
            noChangeLabel={t("project_settings.page_status.no_change")}
          />
        </div>
        <ul className="flex flex-col divide-y divide-subtle">
          {row(
            t("project_settings.automations.auto-archive.title"),
            t("project_settings.automations.auto-archive.duration"),
            monthSelect("archive_in")
          )}
          {row(
            t("project_settings.automations.auto-close.title"),
            t("project_settings.automations.auto-close.duration"),
            monthSelect("close_in")
          )}
          {row(
            t("project_settings.automations.auto-close.auto_close_status"),
            t("workspace_settings.automations.close_state_hint"),
            <OptionSelect
              options={cancelled}
              value={values.close_state}
              onChange={(stateId) => void update({ automations: { ...values, close_state: stateId } })}
              placeholder={t("workspace_settings.automations.first_cancelled")}
              disabled={!isEditable}
            />
          )}
        </ul>
      </div>
    </>
  );
});

/** On a project's settings: says the workspace sets this, with a link there. */
export function ImposedAutomationsNotice({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  return (
    <div className="mt-4 rounded-md border border-subtle-1 bg-layer-1 px-3 py-2.5 text-body-sm-regular text-secondary">
      {t("workspace_settings.automations.imposed")}{" "}
      <Link href={`/${workspaceSlug}/settings/automations`} className="text-accent-primary hover:underline">
        {t("workspace_settings.automations.open_settings")}
      </Link>
    </div>
  );
}
