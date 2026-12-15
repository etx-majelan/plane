/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { CloseOutline } from "@makeplane/propel/icons";
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import {
  ESTIMATE_SYSTEMS,
  EUserPermissions,
  EUserPermissionsLevel,
  estimateCount,
  EEstimateSystem,
} from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { TEstimateSystemKeys } from "@plane/types";
// components
import { EstimateInputRoot } from "@/components/estimates/inputs";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import type { TWorkspaceEstimateValue } from "@/services/majelan/workspace-estimate.service";
import { WorkspaceEstimateService } from "@/services/majelan/workspace-estimate.service";

const service = new WorkspaceEstimateService();
const SYSTEMS = [EEstimateSystem.POINTS, EEstimateSystem.CATEGORIES, EEstimateSystem.TIME] as TEstimateSystemKeys[];

/** The first template of a system, the starting point when an admin picks it. */
const templateOf = (type: TEstimateSystemKeys): TWorkspaceEstimateValue => ({
  type,
  points: Object.values(ESTIMATE_SYSTEMS[type].templates)[0].values.map(({ value }, index) => ({
    key: index + 1,
    value,
  })),
});

export const useWorkspaceEstimate = (workspaceSlug: string) =>
  useSWR(`MAJELAN_WORKSPACE_ESTIMATE_${workspaceSlug}`, () => service.retrieve(workspaceSlug));

type TSystemOption = { id: TEstimateSystemKeys; label: string };

/** The estimate system and points that every project of the workspace uses. */
export const WorkspaceEstimate = observer(function WorkspaceEstimate({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  const { allowPermissions } = useUserPermissions();
  const { data, mutate } = useWorkspaceEstimate(workspaceSlug);
  const isEditable = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);
  const [draft, setDraft] = useState<TWorkspaceEstimateValue | null>(null);
  // point keys repeat across systems: remounts the inputs, which keep their own text, after a system change or a save
  const [revision, setRevision] = useState(0);
  const [isSaving, setIsSaving] = useState(false);

  if (!data) return null;

  const value = draft ?? data.estimate ?? templateOf(EEstimateSystem.TIME);
  const options: TSystemOption[] = SYSTEMS.map((id) => ({ id, label: t(ESTIMATE_SYSTEMS[id].i18n_name) }));
  const setPoints = (points: TWorkspaceEstimateValue["points"]) => setDraft({ ...value, points });

  const save = async () => {
    setIsSaving(true);
    try {
      await mutate(service.update(workspaceSlug, value), { revalidate: false });
      setDraft(null);
      setRevision((n) => n + 1);
      setToast({ type: "success", title: t("workspace_settings.estimates.saved") });
    } catch (err) {
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: (err as TMajelanServiceError)?.error ?? t("error"),
      });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <>
      <SettingsHeading title={t("common.estimates")} description={t("workspace_settings.estimates.description")} />
      {!data.estimate && (
        <p className="mt-4 text-body-sm-regular text-tertiary">{t("workspace_settings.estimates.not_set")}</p>
      )}
      <div className="mt-6 flex max-w-lg flex-col gap-4">
        <div className="flex items-center justify-between gap-4">
          <span className="text-body-sm-medium text-primary">{t("workspace_settings.estimates.system")}</span>
          <Select<TSystemOption>
            getValues={() => options}
            value={options.find((option) => option.id === value.type) ?? null}
            onChange={(id) => {
              setDraft(templateOf(id as TEstimateSystemKeys));
              setRevision((n) => n + 1);
            }}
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
        </div>
        <ul className="flex flex-col gap-2" inert={!isEditable}>
          {value.points.map((point, index) => (
            <li key={`${revision}-${point.key}`} className="flex items-center gap-2">
              <EstimateInputRoot
                estimateType={value.type}
                size="lg"
                value={point.value}
                handleEstimateInputValue={(text) =>
                  setPoints(value.points.map((p, i) => (i === index ? { ...p, value: text } : p)))
                }
              />
              {isEditable && value.points.length > estimateCount.min && (
                <IconButton
                  variant="ghost"
                  size="sm"
                  aria-label={t("workspace_settings.estimates.remove_point")}
                  icon={<Icon icon={CloseOutline} />}
                  onClick={() => setPoints(value.points.filter((_, i) => i !== index))}
                />
              )}
            </li>
          ))}
        </ul>
        {isEditable && (
          <div className="flex items-center gap-2">
            {value.points.length < estimateCount.max && (
              <Button
                variant="secondary"
                size="md"
                stretch="auto"
                label={t("workspace_settings.estimates.add_point")}
                onClick={() =>
                  setPoints([
                    ...value.points,
                    { key: Math.max(0, ...value.points.map((p) => p.key ?? 0)) + 1, value: "" },
                  ])
                }
              />
            )}
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label={t("workspace_settings.estimates.save")}
              onClick={() => void save()}
              loading={isSaving}
            />
          </div>
        )}
      </div>
    </>
  );
});

/** On a project's estimate settings: says the workspace sets them, with a link there. */
export function ImposedEstimateNotice({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  return (
    <div className="mb-4 rounded-md border border-subtle-1 bg-layer-1 px-3 py-2.5 text-body-sm-regular text-secondary">
      {t("workspace_settings.estimates.imposed")}{" "}
      <Link href={`/${workspaceSlug}/settings/estimates`} className="text-accent-primary hover:underline">
        {t("workspace_settings.estimates.open_settings")}
      </Link>
    </div>
  );
}
