/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useTheme } from "next-themes";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
// assets
import darkEpicsAsset from "@/app/assets/empty-state/epics/epics-dark.webp?url";
import lightEpicsAsset from "@/app/assets/empty-state/epics/epics-light.webp?url";
// components
import { DetailedEmptyState } from "@/components/empty-state/detailed-empty-state-root";
import { CreateUpdateEpicModal } from "@/components/epic-modal";
// hooks
import { useUserPermissions } from "@/hooks/store/user";

export const ProjectEpicsEmptyState = observer(function ProjectEpicsEmptyState() {
  const { resolvedTheme } = useTheme();
  const { t } = useTranslation();
  const { allowPermissions } = useUserPermissions();
  const [isEpicModalOpen, setIsEpicModalOpen] = useState(false);
  const canUserCreateEpic = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT
  );

  return (
    <div className="flex h-full w-full items-center justify-center">
      <DetailedEmptyState
        title={t("project_empty_state.epics.title")}
        description={t("project_empty_state.epics.description")}
        assetPath={resolvedTheme === "light" ? lightEpicsAsset : darkEpicsAsset}
        primaryButton={canUserCreateEpic ? { text: t("epic.new"), onClick: () => setIsEpicModalOpen(true) } : undefined}
      />
      <CreateUpdateEpicModal isOpen={isEpicModalOpen} onClose={() => setIsEpicModalOpen(false)} />
    </div>
  );
});
