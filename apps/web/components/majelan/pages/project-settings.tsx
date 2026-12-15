/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TPageStatusSettings } from "@plane/types";
// components
import { StateMappingList } from "@/components/majelan/state-mapping-list";
import { ImposedAutomationsNotice } from "@/components/majelan/workspace-automations";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { PageStatusService, pageStatusSettingsKey } from "@/services/majelan/page-status.service";
// local imports
import { PAGE_STATUSES } from "./status-control";

const pageStatusService = new PageStatusService();

type Props = {
  workspaceSlug: string;
  projectId: string;
};

/** The state each page status moves the work items named in the page title to (project admins). */
export const ProjectPageStatusSettings = observer(function ProjectPageStatusSettings(props: Props) {
  const { workspaceSlug, projectId } = props;
  const { t } = useTranslation();
  const {
    data: settings,
    error,
    mutate,
  } = useSWR<TPageStatusSettings, TMajelanServiceError>(
    pageStatusSettingsKey(projectId),
    () => pageStatusService.getSettings(workspaceSlug, projectId),
    { shouldRetryOnError: false, revalidateOnFocus: false }
  );

  if (error)
    return <p className="text-body-sm-regular text-secondary">{t("project_settings.page_status.load_failed")}</p>;
  if (!settings) return null;

  // PATCH replaces state_mapping, so it always carries the whole mapping.
  const update = (data: TPageStatusSettings) =>
    mutate(pageStatusService.updateSettings(workspaceSlug, projectId, data), {
      optimisticData: data,
      rollbackOnError: true,
      revalidate: true,
    }).catch((err: TMajelanServiceError) =>
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: err?.error ?? t("project_settings.page_status.update_failed"),
      })
    );

  return (
    <>
      {settings.imposed && <ImposedAutomationsNotice workspaceSlug={workspaceSlug} />}
      <StateMappingList
        projectId={projectId}
        disabled={settings.imposed}
        keys={PAGE_STATUSES}
        mapping={settings.state_mapping}
        onChange={(mapping) => void update({ state_mapping: mapping })}
        label={(status) => t(`page_status.${status}`)}
        hint={(status) => t(`project_settings.page_status.hints.${status}`)}
        noChangeLabel={t("project_settings.page_status.no_change")}
      />
    </>
  );
});
