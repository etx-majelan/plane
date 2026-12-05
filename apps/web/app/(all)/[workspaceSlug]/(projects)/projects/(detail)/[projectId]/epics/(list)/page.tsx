/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// components
import { PageHead } from "@/components/core/page-title";
import { EpicList } from "@/components/majelan/epics/epic-list";
// hooks
import { useProject } from "@/hooks/store/use-project";
import type { Route } from "./+types/page";

function ProjectEpicsPage({ params }: Route.ComponentProps) {
  const { workspaceSlug, projectId } = params;
  const { getProjectById } = useProject();
  const project = getProjectById(projectId);

  return (
    <>
      <PageHead title={project?.name ? `${project.name} - Epics` : undefined} />
      <EpicList workspaceSlug={workspaceSlug} projectId={projectId} />
    </>
  );
}

export default observer(ProjectEpicsPage);
