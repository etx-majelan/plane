/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Tooltip } from "@makeplane/propel/components/tooltip";
import { CloseOutline, EpicOutline, WorkItemsOutline } from "@makeplane/propel/icons";
import { StateGroupIcon } from "@plane/blocks/icons";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { ISearchIssueResponse, TProjectIssuesSearchParams, TV1WorkItem } from "@plane/types";
import { generateWorkItemLink } from "@plane/utils";
// components
import { ExistingIssuesListModal } from "@/components/core/modals/existing-issues-list-modal";
import { ListItem } from "@/components/core/list";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";
import { useProject } from "@/hooks/store/use-project";
import { useProjectState } from "@/hooks/store/use-project-state";
// services
import { InitiativeService } from "@/services/majelan/initiative.service";
import { ProjectService } from "@/services/project";

const initiativeService = new InitiativeService();
const projectService = new ProjectService();

type Props = {
  workspaceSlug: string;
  initiativeId: string;
  canEdit: boolean;
};

type RowProps = {
  workspaceSlug: string;
  workItem: TV1WorkItem;
  isEpic: boolean;
  onRemove?: () => void;
};

const WorkItemRow = observer(function WorkItemRow({ workspaceSlug, workItem, isEpic, onRemove }: RowProps) {
  const parentRef = useRef<HTMLDivElement>(null);
  const { t } = useTranslation();
  const { getProjectIdentifierById } = useProject();
  const { getStateById } = useProjectState();
  const projectIdentifier = getProjectIdentifierById(workItem.project);
  const state = getStateById(workItem.state);
  const typeLabel = t(isEpic ? "initiative.type.epic" : "initiative.type.work_item");

  return (
    <div ref={parentRef}>
      <ListItem
        id={`initiative-work-item-${workItem.id}`}
        title={workItem.name}
        itemLink={generateWorkItemLink({
          workspaceSlug,
          projectId: workItem.project,
          issueId: workItem.id,
          projectIdentifier,
          sequenceId: workItem.sequence_id,
          isEpic,
        })}
        prependTitleElement={
          <div className="flex flex-shrink-0 items-center gap-2">
            <Tooltip label={typeLabel}>
              <span className="flex items-center gap-1 rounded-sm border border-subtle px-1.5 text-caption-md-regular text-secondary">
                <Icon size="sm" icon={isEpic ? EpicOutline : WorkItemsOutline} />
                {typeLabel}
              </span>
            </Tooltip>
            <span className="text-caption-md-regular whitespace-nowrap text-tertiary">
              {projectIdentifier}-{workItem.sequence_id}
            </span>
          </div>
        }
        quickActionElement={
          <div className="flex items-center gap-3">
            <Tooltip label={state?.name ?? t("initiative.state.label")}>
              <Icon
                size="md"
                icon={
                  <StateGroupIcon
                    stateGroup={state?.group ?? "backlog"}
                    color={state?.color}
                    percentage={state?.order}
                  />
                }
              />
            </Tooltip>
            {onRemove && (
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={t("initiative.remove")}
                icon={<Icon icon={CloseOutline} />}
                onClick={onRemove}
              />
            )}
          </div>
        }
        parentRef={parentRef}
      />
    </div>
  );
});

export const InitiativeWorkItemsTab = observer(function InitiativeWorkItemsTab(props: Props) {
  const { workspaceSlug, initiativeId, canEdit } = props;
  const { t } = useTranslation();
  const { fetchInitiative } = useInitiatives();
  const { joinedProjectIds } = useProject();
  const [isModalOpen, setIsModalOpen] = useState(false);
  const { data, mutate } = useSWR(`MAJELAN_INITIATIVE_WORK_ITEMS_${workspaceSlug}_${initiativeId}`, () =>
    Promise.all([
      initiativeService.listWorkItems(workspaceSlug, initiativeId),
      initiativeService.listEpics(workspaceSlug, initiativeId),
    ])
  );

  const [workItems = [], epics = []] = data ?? [];
  const epicIds = new Set(epics.map((epic) => epic.id));
  const rows = [...epics, ...workItems.filter((workItem) => !epicIds.has(workItem.id))];

  // Progress counts the linked work items, so the initiative is refetched with the list.
  const refresh = () => Promise.all([mutate(), fetchInitiative(workspaceSlug, initiativeId)]);
  const showError = () =>
    setToast({ type: "error", title: t("common.error.label"), message: t("initiative.link_failed") });

  const handleAdd = async (issues: ISearchIssueResponse[]) => {
    await initiativeService
      .addWorkItems(
        workspaceSlug,
        initiativeId,
        issues.map((issue) => issue.id)
      )
      .catch(showError);
    await refresh();
  };
  const handleRemove = (workItemId: string) =>
    initiativeService.removeWorkItems(workspaceSlug, initiativeId, [workItemId]).catch(showError).then(refresh);

  // shortcut: the project search with workspace_search ignores its project and scopes by membership;
  // replace with a workspace-level search endpoint if upstream adds one.
  const searchWorkspace = async (params: TProjectIssuesSearchParams) =>
    joinedProjectIds[0]
      ? projectService.projectIssuesSearch(workspaceSlug, joinedProjectIds[0], { ...params, workspace_search: true })
      : [];

  return (
    <div className="flex flex-col gap-3 pt-3">
      {canEdit && (
        <div>
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            label={t("initiative.add_work_items")}
            onClick={() => setIsModalOpen(true)}
          />
          <ExistingIssuesListModal
            workspaceSlug={workspaceSlug}
            isOpen={isModalOpen}
            handleClose={() => setIsModalOpen(false)}
            searchParams={{}}
            handleOnSubmit={handleAdd}
            // Hidden rather than preselected: unticking a linked item would not unlink it.
            shouldHideIssue={(issue) => rows.some((row) => row.id === issue.id)}
            workItemSearchServiceCallback={searchWorkspace}
          />
        </div>
      )}
      {data && rows.length === 0 && (
        <p className="text-body-sm-regular text-tertiary">{t("initiative.no_work_items")}</p>
      )}
      <div className="flex flex-col">
        {rows.map((workItem) => (
          <WorkItemRow
            key={workItem.id}
            workspaceSlug={workspaceSlug}
            workItem={workItem}
            isEpic={epicIds.has(workItem.id)}
            onRemove={canEdit ? () => handleRemove(workItem.id) : undefined}
          />
        ))}
      </div>
    </div>
  );
});
