/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// plane imports
import { Button } from "@makeplane/propel/elements/button";
import { EpicOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
// components
import { CommonProjectBreadcrumbs } from "@/components/breadcrumbs/common";
import { useProjectCrumbProps } from "@/components/breadcrumbs/use-project-crumb-props";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { CreateUpdateEpicModal } from "@/components/epic-modal";
// hooks
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";

export const ProjectEpicsHeader = observer(function ProjectEpicsHeader() {
  const { workspaceSlug, projectId } = useParams();
  const projectCrumb = useProjectCrumbProps(workspaceSlug?.toString(), projectId?.toString());
  const { t } = useTranslation();
  // store hooks
  const { loader } = useProject();
  const { allowPermissions } = useUserPermissions();
  // states
  const [isEpicModalOpen, setIsEpicModalOpen] = useState(false);
  // derived values
  const canUserCreateEpic = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT
  );

  return (
    <Header>
      <Header.LeftItem>
        <Breadcrumbs isLoading={loader === "init-loader"}>
          <CommonProjectBreadcrumbs
            workspaceSlug={workspaceSlug?.toString()}
            projectId={projectId?.toString()}
            {...projectCrumb}
          />
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink
                label={t("sidebar.epics")}
                href={`/${workspaceSlug}/projects/${projectId}/epics/`}
                icon={<EpicOutline className="h-4 w-4 text-tertiary" />}
                isLast
              />
            }
            isLast
          />
        </Breadcrumbs>
      </Header.LeftItem>
      {canUserCreateEpic && (
        <Header.RightItem>
          <Button variant="primary" size="md" stretch="auto" type="button" onClick={() => setIsEpicModalOpen(true)}>
            {t("epic.new")}
          </Button>
          <CreateUpdateEpicModal isOpen={isEpicModalOpen} onClose={() => setIsEpicModalOpen(false)} />
        </Header.RightItem>
      )}
    </Header>
  );
});
