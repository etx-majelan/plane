/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import Link from "next/link";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { useTranslation } from "@plane/i18n";
// assets
import SlackLogo from "@/app/assets/services/slack.png?url";
// components
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
// local imports
import type { Route } from "./+types/page";
import { IntegrationsWorkspaceSettingsHeader } from "./header";

// majelanX: CE's legacy integrations list called a dead API; the fork lists its own integrations.
function WorkspaceIntegrationsPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  const { t } = useTranslation();
  const { currentWorkspace } = useWorkspace();
  const pageTitle = currentWorkspace?.name
    ? `${currentWorkspace.name} - ${t("workspace_settings.settings.integrations.title")}`
    : undefined;

  return (
    <SettingsContentWrapper header={<IntegrationsWorkspaceSettingsHeader />}>
      <PageHead title={pageTitle} />
      <section className="w-full">
        <SettingsHeading
          title={t("workspace_settings.settings.integrations.title")}
          description={t("workspace_settings.settings.integrations.description")}
        />
        <div className="mt-7 flex items-center justify-between gap-4 border-b border-subtle py-4">
          <div className="flex items-start gap-4">
            <img src={SlackLogo} className="size-10 flex-shrink-0 object-cover" alt="Slack" />
            <div>
              <h3 className="text-body-sm-medium">{t("workspace_settings.slack.title")}</h3>
              <p className="text-body-xs-regular text-secondary">{t("workspace_settings.slack.description")}</p>
            </div>
          </div>
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            label={t("workspace_settings.slack.configure")}
            nativeButton={false}
            render={<Link href={`/${workspaceSlug}/settings/integrations/slack`} />}
          />
        </div>
      </section>
    </SettingsContentWrapper>
  );
}

export default observer(WorkspaceIntegrationsPage);
