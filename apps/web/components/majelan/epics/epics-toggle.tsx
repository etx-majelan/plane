/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { setToast } from "@plane/blocks/toast";
import { Switch } from "@makeplane/propel/components/switch";
// components
import { SettingsBoxedControlItem } from "@/components/settings/boxed-control-item";
// hooks
import { useProjectEpics } from "@/hooks/use-project-epics";

type Props = {
  workspaceSlug: string;
  projectId: string;
  isAdmin: boolean;
};

export const ProjectEpicsToggle = observer(function ProjectEpicsToggle(props: Props) {
  const { workspaceSlug, projectId, isAdmin } = props;
  const { t } = useTranslation();
  const { isEnabled, setEnabled } = useProjectEpics(workspaceSlug, projectId);

  // The API refuses to turn epics off while the project still has some: show its message.
  const handleToggle = async (value: boolean) => {
    try {
      await setEnabled(value);
      setToast({ type: "success", title: "Success!", message: "Project feature updated successfully." });
    } catch (error) {
      setToast({
        type: "error",
        title: "Error!",
        message:
          (error as { error?: string } | undefined)?.error ??
          "Something went wrong while updating project feature. Please try again.",
      });
    }
  };

  return (
    <SettingsBoxedControlItem
      title={
        <span>
          {t("common.actions.enable")} <span className="lowercase">{t("common.epics")}</span>
        </span>
      }
      description={t("epics_description")}
      control={
        <Switch
          size="sm"
          checked={isEnabled === true}
          onCheckedChange={(value) => void handleToggle(value)}
          disabled={!isAdmin || isEnabled === undefined}
          aria-label="Toggle project feature"
        />
      }
    />
  );
});
