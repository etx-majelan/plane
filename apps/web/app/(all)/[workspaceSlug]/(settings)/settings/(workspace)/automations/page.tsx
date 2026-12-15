/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
// components
import { PageHead } from "@/components/core/page-title";
import { WorkspaceAutomations } from "@/components/majelan/workspace-automations";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
// local imports
import type { Route } from "./+types/page";
import { AutomationsWorkspaceSettingsHeader } from "./header";

function WorkspaceAutomationsPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  const { t } = useTranslation();
  const { currentWorkspace } = useWorkspace();
  const pageTitle = currentWorkspace?.name
    ? `${currentWorkspace.name} - ${t("project_settings.automations.heading")}`
    : undefined;

  return (
    <SettingsContentWrapper header={<AutomationsWorkspaceSettingsHeader />}>
      <PageHead title={pageTitle} />
      <section className="w-full">
        <WorkspaceAutomations workspaceSlug={workspaceSlug} />
      </section>
    </SettingsContentWrapper>
  );
}

export default observer(WorkspaceAutomationsPage);
