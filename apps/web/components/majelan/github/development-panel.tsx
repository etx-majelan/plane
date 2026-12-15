/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { GitBranchOutline, Github } from "@makeplane/propel/icons";
import { EntityDetailWidgetSection } from "@plane/blocks/entity-detail";
import { useTranslation } from "@plane/i18n";
import type { TIssueServiceType } from "@plane/types";
// services
import { GithubService, githubDevelopmentKey } from "@/services/majelan/github.service";
// local imports
import { CreateBranchModal } from "./create-branch-modal";
import { DevelopmentLists } from "./development-lists";

const githubService = new GithubService();

type Props = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled: boolean;
  issueServiceType: TIssueServiceType;
};

/** The work item's GitHub activity; hidden while loading, on any error (a guest gets 403) and when the module is off. */
export const WorkItemDevelopmentPanel = observer(function WorkItemDevelopmentPanel(props: Props) {
  const { workspaceSlug, projectId, issueId, disabled, issueServiceType } = props;
  const { t } = useTranslation();
  const [isOpen, setIsOpen] = useState(true);
  const [isCreateBranchOpen, setIsCreateBranchOpen] = useState(false);
  // Refetch on focus (back from GitHub) only once it answered configured: guests (403) and module-off stay quiet.
  const [refreshOnFocus, setRefreshOnFocus] = useState(false);
  const { data, error } = useSWR(
    githubDevelopmentKey(issueId),
    () => githubService.getDevelopment(workspaceSlug, projectId, issueId),
    { shouldRetryOnError: false, revalidateOnFocus: refreshOnFocus }
  );
  useEffect(() => setRefreshOnFocus(!!data?.configured), [data?.configured]);

  if (error || !data?.configured) return null;

  return (
    <>
      <EntityDetailWidgetSection
        title={t("development.title")}
        count={data.pull_requests.length + data.branches.length + data.commits.length}
        isOpen={isOpen}
        onToggle={() => setIsOpen((open) => !open)}
        titleAccessory={<Icon icon={Github} size="sm" tint="tertiary" />}
        actions={
          !disabled ? (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              icon={<Icon icon={GitBranchOutline} />}
              label={t("development.create_branch.label")}
              onClick={() => setIsCreateBranchOpen(true)}
            />
          ) : undefined
        }
      >
        {data.state_lock && (
          <p className="mb-2 text-caption-md-regular text-tertiary">{t(`work_item_state_lock.${data.state_lock}`)}</p>
        )}
        <DevelopmentLists development={data} />
      </EntityDetailWidgetSection>
      <CreateBranchModal
        isOpen={isCreateBranchOpen}
        onClose={() => setIsCreateBranchOpen(false)}
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        issueId={issueId}
        branchSuffix={data.branch_suffix}
        issueServiceType={issueServiceType}
      />
    </>
  );
});
