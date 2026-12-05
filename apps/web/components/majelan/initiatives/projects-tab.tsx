/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { CloseOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TInitiative, TV1Project } from "@plane/types";
// components
import { ListItem } from "@/components/core/list";
import { ProjectSelect } from "@/components/dropdowns/project/project-select";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";
// services
import { InitiativeService } from "@/services/majelan/initiative.service";

const initiativeService = new InitiativeService();

type Props = {
  workspaceSlug: string;
  initiative: TInitiative;
  canEdit: boolean;
};

function ProjectRow(props: { workspaceSlug: string; project: TV1Project; onRemove?: () => void }) {
  const { workspaceSlug, project, onRemove } = props;
  const parentRef = useRef<HTMLDivElement>(null);
  const { t } = useTranslation();

  return (
    <div ref={parentRef}>
      <ListItem
        id={`initiative-project-${project.id}`}
        title={project.name}
        itemLink={`/${workspaceSlug}/projects/${project.id}/issues/`}
        prependTitleElement={
          <span className="flex-shrink-0 text-caption-md-regular whitespace-nowrap text-tertiary">
            {project.identifier}
          </span>
        }
        quickActionElement={
          onRemove && (
            <IconButton
              variant="ghost"
              size="sm"
              aria-label={t("initiative.remove")}
              icon={<Icon icon={CloseOutline} />}
              onClick={onRemove}
            />
          )
        }
        parentRef={parentRef}
      />
    </div>
  );
}

export const InitiativeProjectsTab = observer(function InitiativeProjectsTab(props: Props) {
  const { workspaceSlug, initiative, canEdit } = props;
  const { t } = useTranslation();
  const { fetchInitiative } = useInitiatives();
  const { data: projects, mutate } = useSWR(`MAJELAN_INITIATIVE_PROJECTS_${workspaceSlug}_${initiative.id}`, () =>
    initiativeService.listProjects(workspaceSlug, initiative.id)
  );

  // The initiative's project_ids change with the links.
  const refresh = () => Promise.all([mutate(), fetchInitiative(workspaceSlug, initiative.id)]);
  const showError = () =>
    setToast({ type: "error", title: t("common.error.label"), message: t("initiative.link_failed") });
  const handleAdd = (projectId: string | null) => {
    if (!projectId) return;
    initiativeService.addProjects(workspaceSlug, initiative.id, [projectId]).catch(showError).then(refresh);
  };
  const handleRemove = (projectId: string) =>
    initiativeService.removeProjects(workspaceSlug, initiative.id, [projectId]).catch(showError).then(refresh);

  return (
    <div className="flex flex-col gap-3 pt-3">
      {canEdit && (
        <div>
          <ProjectSelect
            variant="pill-sm"
            value={null}
            onChange={handleAdd}
            placeholder={t("initiative.add_project")}
            filterOption={(projectId) => !initiative.project_ids.includes(projectId)}
          />
        </div>
      )}
      {projects && projects.length === 0 && (
        <p className="text-body-sm-regular text-tertiary">{t("initiative.no_projects")}</p>
      )}
      <div className="flex flex-col">
        {projects?.map((project) => (
          <ProjectRow
            key={project.id}
            workspaceSlug={workspaceSlug}
            project={project}
            onRemove={canEdit ? () => handleRemove(project.id) : undefined}
          />
        ))}
      </div>
    </div>
  );
});
