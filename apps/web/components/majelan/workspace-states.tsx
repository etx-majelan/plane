/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel, STATE_GROUPS } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { TStateOperationsCallbacks } from "@plane/types";
// components
import { GroupList, ProjectStateLoader } from "@/components/project-states";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { WorkspaceStatesService } from "@/services/majelan/workspace-states.service";

const service = new WorkspaceStatesService();

/** The workspace state template; an empty list means each project still manages its own states. */
export const useWorkspaceStates = (workspaceSlug: string) =>
  useSWR(`MAJELAN_WORKSPACE_STATES_${workspaceSlug}`, () => service.list(workspaceSlug));

export const WorkspaceStates = observer(function WorkspaceStates({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  const { allowPermissions } = useUserPermissions();
  const { data: states, mutate } = useWorkspaceStates(workspaceSlug);
  const isEditable = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);

  const grouped = useMemo(
    () =>
      states &&
      Object.fromEntries(
        Object.keys(STATE_GROUPS)
          .filter((group) => group !== "triage")
          .map((group) => [group, states.filter((state) => state.group === group)])
      ),
    [states]
  );

  const callbacks: TStateOperationsCallbacks = useMemo(() => {
    // The server answers a refused change with its reason, shown as is
    const run = async <T,>(call: Promise<T>) => {
      try {
        return await call;
      } catch (err) {
        const reason = (err as TMajelanServiceError)?.error;
        if (reason) setToast({ type: "error", title: t("error"), message: reason });
        throw err;
      } finally {
        await mutate();
      }
    };
    return {
      createState: (data) => run(service.create(workspaceSlug, data)),
      updateState: (stateId, data) => run(service.update(workspaceSlug, stateId, data)),
      deleteState: (stateId) => run(service.remove(workspaceSlug, stateId)),
      moveStatePosition: (stateId, data) =>
        run(service.update(workspaceSlug, stateId, { sequence: data.sequence })).then(() => undefined),
      markStateAsDefault: (stateId) =>
        run(service.update(workspaceSlug, stateId, { default: true })).then(() => undefined),
    };
  }, [workspaceSlug, mutate, t]);

  return (
    <>
      <SettingsHeading title={t("common.states")} description={t("workspace_settings.states.description")} />
      <div className="mt-6">
        {!grouped ? (
          <ProjectStateLoader />
        ) : (
          <>
            {states?.length === 0 && (
              <p className="pb-4 text-body-sm-regular text-tertiary">{t("workspace_settings.states.empty")}</p>
            )}
            <GroupList groupedStates={grouped} stateOperationsCallbacks={callbacks} isEditable={isEditable} />
          </>
        )}
      </div>
    </>
  );
});

/** On a project's state settings: says the workspace sets the states, with a link there. */
export const ImposedStatesNotice = observer(function ImposedStatesNotice({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  return (
    <div className="mt-4 rounded-md border border-subtle-1 bg-layer-1 px-3 py-2.5 text-body-sm-regular text-secondary">
      {t("workspace_settings.states.imposed")}{" "}
      <Link href={`/${workspaceSlug}/settings/states`} className="text-accent-primary hover:underline">
        {t("workspace_settings.states.open_settings")}
      </Link>
    </div>
  );
});
