/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { StateGroupIcon } from "@plane/blocks/icons";
import { Icon } from "@makeplane/propel/components/icon";
import { Tooltip } from "@makeplane/propel/components/tooltip";
import type { TEpicWithProgress } from "@plane/types";
import { generateWorkItemLink } from "@plane/utils";
// components
import { ListItem } from "@/components/core/list";
import { ButtonAvatars } from "@/components/dropdowns/member/avatar";
import { ProjectEpicsEmptyState } from "@/components/issues/issue-layouts/empty-states/project-epic";
import { ProgressBar } from "@/components/majelan/progress-bar";
// hooks
import { useProject } from "@/hooks/store/use-project";
import { useProjectState } from "@/hooks/store/use-project-state";
// services
import { EpicService } from "@/services/majelan/epic.service";
// local imports
import { getEpicsProgressKey } from "./keys";

const epicService = new EpicService();

type Props = {
  workspaceSlug: string;
  projectId: string;
};

const EpicListRow = observer(function EpicListRow(props: { workspaceSlug: string; epic: TEpicWithProgress }) {
  const { workspaceSlug, epic } = props;
  const parentRef = useRef<HTMLDivElement>(null);
  // store hooks
  const { getProjectIdentifierById } = useProject();
  const { getStateById } = useProjectState();
  // derived values
  const projectIdentifier = getProjectIdentifierById(epic.project);
  const state = epic.state ? getStateById(epic.state) : undefined;

  return (
    <div ref={parentRef}>
      <ListItem
        id={`epic-${epic.id}`}
        title={epic.name}
        itemLink={generateWorkItemLink({
          workspaceSlug,
          projectId: epic.project,
          issueId: epic.id,
          projectIdentifier,
          sequenceId: epic.sequence_id,
          isEpic: true,
        })}
        prependTitleElement={
          <span className="flex-shrink-0 text-caption-md-regular whitespace-nowrap text-tertiary">
            {projectIdentifier}-{epic.sequence_id}
          </span>
        }
        quickActionElement={
          <div className="flex items-center gap-3">
            <Tooltip label={state?.name ?? "State"}>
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
            {epic.assignees.length > 0 && (
              <ButtonAvatars showTooltip={false} userIds={epic.assignees} size="xs" max={3} />
            )}
            <ProgressBar progress={epic.progress} />
          </div>
        }
        parentRef={parentRef}
      />
    </div>
  );
});

export const EpicList = observer(function EpicList(props: Props) {
  const { workspaceSlug, projectId } = props;
  const { data: epics } = useSWR(getEpicsProgressKey(workspaceSlug, projectId), () =>
    epicService.listWithProgress(workspaceSlug, projectId)
  );

  if (!epics) return null;
  if (epics.length === 0) return <ProjectEpicsEmptyState />;

  // oxlint-disable-next-line unicorn/no-array-sort
  const sortedEpics = [...epics].sort((a, b) => a.sequence_id - b.sequence_id);

  return (
    <div className="flex h-full w-full flex-col overflow-y-auto">
      {sortedEpics.map((epic) => (
        <EpicListRow key={epic.id} workspaceSlug={workspaceSlug} epic={epic} />
      ))}
    </div>
  );
});
