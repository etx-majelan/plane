/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { PagesOutline } from "@makeplane/propel/icons";
import { EntityDetailWidgetSection } from "@plane/blocks/entity-detail";
import { useTranslation } from "@plane/i18n";
// services
import { PageStatusService, workItemPagesKey } from "@/services/majelan/page-status.service";
// local imports
import { PageStatusBadge } from "./status-control";

const pageStatusService = new PageStatusService();

type Props = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
};

/** The project pages citing the work item, the ones whose title names it first; hidden when none, or on any error. */
export const WorkItemPagesPanel = observer(function WorkItemPagesPanel(props: Props) {
  const { workspaceSlug, projectId, issueId } = props;
  const { t } = useTranslation();
  const [isOpen, setIsOpen] = useState(true);
  const { data, error } = useSWR(
    workItemPagesKey(issueId),
    () => pageStatusService.getWorkItemPages(workspaceSlug, projectId, issueId),
    { shouldRetryOnError: false }
  );

  if (error || !data?.length) return null;

  return (
    <EntityDetailWidgetSection
      title={t("work_item_pages.title")}
      count={data.length}
      isOpen={isOpen}
      onToggle={() => setIsOpen((open) => !open)}
      titleAccessory={<Icon icon={PagesOutline} size="sm" tint="tertiary" />}
    >
      <ul className="flex flex-col gap-2">
        {data.map((page) => (
          <li key={page.id} className="flex min-w-0 items-center gap-2 text-body-xs-regular">
            <Icon icon={PagesOutline} size="sm" tint="tertiary" />
            <Link
              href={`/${workspaceSlug}/projects/${projectId}/pages/${page.id}`}
              className="truncate text-primary hover:underline"
            >
              {page.name || t("work_item_pages.untitled")}
            </Link>
            <PageStatusBadge status={page.status} />
            {page.drives && <span className="shrink-0 text-tertiary">{t("work_item_pages.drives")}</span>}
          </li>
        ))}
      </ul>
    </EntityDetailWidgetSection>
  );
});
