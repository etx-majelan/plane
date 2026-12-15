/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { useTranslation } from "@plane/i18n";
import type { TGithubRepository } from "@plane/types";
// assets
import GithubLogo from "@/app/assets/services/github.png?url";
import SlackLogo from "@/app/assets/services/slack.png?url";
// components
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { GithubService, githubRepositoriesKey } from "@/services/majelan/github.service";
// local imports
import type { Route } from "./+types/page";
import { IntegrationsWorkspaceSettingsHeader } from "./header";

const githubService = new GithubService();

type IntegrationRowProps = { logo: string; title: string; description: string; href: string; children?: ReactNode };

function IntegrationRow({ logo, title, description, href, children }: IntegrationRowProps) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center justify-between gap-4 border-b border-subtle py-4">
      <div className="flex items-start gap-4">
        <img src={logo} className="size-10 flex-shrink-0 object-cover" alt="" />
        <div>
          <h3 className="text-body-sm-medium">{title}</h3>
          <p className="text-body-xs-regular text-secondary">{description}</p>
          {children}
        </div>
      </div>
      <Button
        variant="secondary"
        size="md"
        stretch="auto"
        label={t("workspace_settings.slack.configure")}
        aria-label={`${t("workspace_settings.slack.configure")} ${title}`}
        nativeButton={false}
        render={<Link href={href} />}
      />
    </div>
  );
}

/** The organization comes from the repositories the GitHub App reaches: it is installed in a single one. */
function GithubStatus({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  const { data: repositories, error } = useSWR<TGithubRepository[], TMajelanServiceError>(
    githubRepositoriesKey(workspaceSlug),
    () => githubService.getRepositories(workspaceSlug),
    { shouldRetryOnError: false, revalidateOnFocus: false }
  );
  if (!error && !repositories) return null;
  let status: string;
  if (error)
    status = t(error.status === 404 ? "project_settings.github.not_configured" : "project_settings.github.load_failed");
  else if (repositories?.length)
    status = t("workspace_settings.github.connected", {
      organization: repositories[0].full_name.split("/")[0],
      count: repositories.length,
    });
  else status = t("workspace_settings.github.no_repositories");
  return <p className="mt-1 text-body-xs-regular text-tertiary">{status}</p>;
}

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
        <div className="mt-7">
          <IntegrationRow
            logo={GithubLogo}
            title={t("workspace_settings.github.title")}
            description={t("workspace_settings.github.description")}
            href={`/${workspaceSlug}/settings/automations`}
          >
            <GithubStatus workspaceSlug={workspaceSlug} />
          </IntegrationRow>
          <IntegrationRow
            logo={SlackLogo}
            title={t("workspace_settings.slack.title")}
            description={t("workspace_settings.slack.description")}
            href={`/${workspaceSlug}/settings/integrations/slack`}
          />
        </div>
      </section>
    </SettingsContentWrapper>
  );
}

export default observer(WorkspaceIntegrationsPage);
