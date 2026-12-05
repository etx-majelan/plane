/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import useSWR, { mutate } from "swr";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { Pill } from "@makeplane/propel/components/pill";
import { ChevronDownOutline } from "@makeplane/propel/icons";
// store hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useUserPermissions } from "@/hooks/store/user";
import { useProjectEpics } from "@/hooks/use-project-epics";
// components
import { IssueIdentifier } from "@/components/issues/issue-detail/issue-identifier";
import { getEpicsProgressKey } from "@/components/majelan/epics/keys";
// services
import { EpicService } from "@/services/majelan/epic.service";

const epicService = new EpicService();

export type TIssueTypeSwitcherProps = {
  issueId: string;
  disabled: boolean;
};

export const IssueTypeSwitcher = observer(function IssueTypeSwitcher(props: TIssueTypeSwitcherProps) {
  const { issueId, disabled } = props;
  // router
  const { workspaceSlug: routerWorkspaceSlug } = useParams();
  const workspaceSlug = routerWorkspaceSlug?.toString();
  // store hooks
  const { t } = useTranslation();
  const {
    issue: { getIssueById },
    rootIssueStore,
    fetchActivities,
  } = useIssueDetail();
  const { allowPermissions } = useUserPermissions();
  // derived values
  const issue = getIssueById(issueId);
  const projectId = issue?.project_id ?? undefined;
  const { isEnabled } = useProjectEpics(workspaceSlug, projectId);
  // The work item payload has no type, so the project's epic list tells which items are epics.
  const epicsKey = isEnabled && workspaceSlug && projectId ? getEpicsProgressKey(workspaceSlug, projectId) : null;
  const { data: epics } = useSWR(epicsKey, () =>
    workspaceSlug && projectId ? epicService.listWithProgress(workspaceSlug, projectId) : []
  );

  if (!issue || !issue.project_id) return <></>;

  const identifier = (
    <IssueIdentifier issueId={issueId} projectId={issue.project_id} size="md" enableClickToCopyIdentifier />
  );
  if (!isEnabled || !workspaceSlug || !projectId) return identifier;

  const isEpic = epics ? epics.some((epic) => epic.id === issueId) : !!issue.is_epic;
  const typeLabel = (epic: boolean) => (epic ? t("epic.label", { count: 1 }) : t("issue.label", { count: 1 }));
  const canSwitch =
    !disabled &&
    allowPermissions(
      [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
      EUserPermissionsLevel.PROJECT,
      workspaceSlug,
      projectId
    );

  const handleSwitch = async (toEpic: boolean) => {
    if (toEpic === isEpic) return;
    try {
      const res = await epicService.switchType(workspaceSlug, projectId, issueId, toEpic);
      await mutate(getEpicsProgressKey(workspaceSlug, projectId));
      rootIssueStore.issues.updateIssue(issueId, { is_epic: res.is_epic });
      void fetchActivities(workspaceSlug, projectId, issueId);
    } catch (error) {
      setToast({
        type: "error",
        title: t("error"),
        message: (error as { error?: string } | undefined)?.error ?? t("epic.switch_type_failed"),
      });
    }
  };

  return (
    <div className="flex items-center gap-2">
      {identifier}
      {canSwitch ? (
        <Menu>
          <MenuTrigger
            render={
              <Pill
                size="sm"
                variant="outline"
                render={<button type="button" />}
                label={typeLabel(isEpic)}
                endIcon={<ChevronDownOutline className="size-3.5" />}
              />
            }
          />
          <MenuContent side="bottom" align="start">
            {[false, true].map((value) => (
              <MenuItem
                key={String(value)}
                label={typeLabel(value)}
                selected={value === isEpic}
                onClick={() => void handleSwitch(value)}
              />
            ))}
          </MenuContent>
        </Menu>
      ) : (
        <Pill size="sm" variant="outline" label={typeLabel(isEpic)} />
      )}
    </div>
  );
});
