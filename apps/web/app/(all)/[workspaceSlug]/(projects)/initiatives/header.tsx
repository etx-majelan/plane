/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { InitiativeOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
// components
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { InitiativeListFilters } from "@/components/majelan/initiatives/list-filters";
import { CreateUpdateInitiativeModal } from "@/components/majelan/initiatives/modal";
// hooks
import { useUserPermissions } from "@/hooks/store/user";

export const WorkspaceInitiativesHeader = observer(function WorkspaceInitiativesHeader() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { t } = useTranslation();
  const { allowPermissions } = useUserPermissions();
  // states
  const [isModalOpen, setIsModalOpen] = useState(false);
  // derived values
  const canCreate = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.WORKSPACE,
    slug
  );

  return (
    <Header>
      <Header.LeftItem>
        <Breadcrumbs>
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink
                label={t("initiative.label")}
                href={`/${slug}/initiatives/`}
                icon={<InitiativeOutline className="size-4 text-tertiary" />}
                isLast
              />
            }
            isLast
          />
        </Breadcrumbs>
      </Header.LeftItem>
      <Header.RightItem>
        <InitiativeListFilters workspaceSlug={slug} />
        {canCreate && (
          <>
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label={t("initiative.new")}
              onClick={() => setIsModalOpen(true)}
            />
            <CreateUpdateInitiativeModal
              isOpen={isModalOpen}
              onClose={() => setIsModalOpen(false)}
              workspaceSlug={slug}
            />
          </>
        )}
      </Header.RightItem>
    </Header>
  );
});
