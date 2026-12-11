/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
// plane imports
import { Badge } from "@makeplane/propel/components/badge";
import type { BadgeVariant } from "@makeplane/propel/components/badge";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { Button as ButtonElement } from "@makeplane/propel/elements/button";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TPageStatus, TPageStatusDetail } from "@plane/types";
import { generateWorkItemLink } from "@plane/utils";
// hooks
import { useProject } from "@/hooks/store/use-project";
import useDebounce from "@/hooks/use-debounce";
import { useQueryParams } from "@/hooks/use-query-params";
// local imports
import { PANE_TAB_PARAM } from "./comments/use-page-comments";
import { usePageReviewers } from "./reviewers-control";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import {
  PageStatusService,
  isPageReviewKey,
  pageStatusKey,
  workItemPagesKey,
} from "@/services/majelan/page-status.service";
// store
import type { TPageInstance } from "@/store/pages/base-page";

const pageStatusService = new PageStatusService();

export const PAGE_STATUSES: TPageStatus[] = ["draft", "in_review", "changes_requested", "approved", "rejected"];

const STATUS_VARIANT: Record<TPageStatus, BadgeVariant> = {
  draft: "grey",
  in_review: "warning",
  changes_requested: "danger",
  approved: "success",
  rejected: "danger",
};

export function PageStatusBadge({ status }: { status: TPageStatus }) {
  const { t } = useTranslation();
  return <Badge size="sm" variant={STATUS_VARIANT[status]} label={t(`page_status.${status}`)} />;
}

/** The page's status menu and the work items its title names; hidden outside a project and on any error (guests). */
export const PageStatusControl = observer(function PageStatusControl({ page }: { page: TPageInstance }) {
  const { workspaceSlug, projectId } = useParams<{ workspaceSlug?: string; projectId?: string }>();
  const { t } = useTranslation();
  const { getProjectIdentifierById } = useProject();
  const router = useRouter();
  const { updateQueryParams } = useQueryParams();
  const { mutate: mutateKey } = useSWRConfig();
  // The title on screen, which Plane saves seconds later: the links follow it once typing pauses.
  const title = useDebounce(page.name, 1000);
  const { data, error, mutate } = useSWR<TPageStatusDetail, TMajelanServiceError>(
    workspaceSlug && projectId && page.id ? [...pageStatusKey(page.id), title] : null,
    () => pageStatusService.getStatus(workspaceSlug!, projectId!, page.id!, title),
    { shouldRetryOnError: false, revalidateOnFocus: false, keepPreviousData: true }
  );

  const { data: reviews } = usePageReviewers(page);

  if (!workspaceSlug || !projectId || !page.id || error || !data) return null;

  // With active reviewers the API only lets members set Draft and admins force a result.
  const locked = !!reviews?.reviewers.some((reviewer) => reviewer.active);
  const menuStatuses: TPageStatus[] = locked
    ? ["draft", ...(reviews?.can_force ? (["approved", "rejected"] as const) : [])]
    : PAGE_STATUSES.filter((status) => status !== "changes_requested");

  const setStatus = (status: TPageStatus) =>
    mutate(pageStatusService.updateStatus(workspaceSlug, projectId, page.id!, status, page.name), {
      optimisticData: { ...data, status },
      rollbackOnError: true,
      revalidate: false,
    })
      .then((detail) => {
        detail?.work_items.forEach((workItem) => void mutateKey(workItemPagesKey(workItem.id)));
        // the reviewers popover follows
        return mutateKey(isPageReviewKey(page.id!));
      })
      .catch((err: TMajelanServiceError) => {
        // Only the approval gate (400 with a count) sends the user to the open threads.
        const openThreads = err?.status === 400 ? err.open_threads : undefined;
        if (openThreads) router.push(updateQueryParams({ paramsToAdd: { [PANE_TAB_PARAM]: "comments" } }));
        setToast({
          type: "error",
          title: t("common.error.label"),
          message: openThreads
            ? t("page_status.open_threads", { count: openThreads })
            : (err?.error ?? t("page_status.update_failed")),
        });
      });

  return (
    <div className="flex items-center gap-1">
      {page.canCurrentUserEditPage && !page.archived_at ? (
        <Menu>
          <MenuTrigger
            render={<ButtonElement variant="ghost" size="sm" stretch="auto" aria-label={t("page_status.label")} />}
          >
            <PageStatusBadge status={data.status} />
          </MenuTrigger>
          <MenuContent side="bottom" align="end">
            {menuStatuses.map((status) => (
              <MenuItem
                key={status}
                label={t(`page_status.${status}`)}
                selected={status === data.status}
                onClick={() => status !== data.status && void setStatus(status)}
              />
            ))}
          </MenuContent>
        </Menu>
      ) : (
        <PageStatusBadge status={data.status} />
      )}
      {data.work_items.map((workItem) => {
        const projectIdentifier = getProjectIdentifierById(workItem.project_id);
        return (
          <Link
            key={workItem.id}
            href={generateWorkItemLink({
              workspaceSlug,
              projectId: workItem.project_id,
              issueId: workItem.id,
              projectIdentifier,
              sequenceId: workItem.sequence_id,
            })}
            title={workItem.name}
            className="text-body-xs-medium text-secondary hover:underline"
          >
            {projectIdentifier}-{workItem.sequence_id}
          </Link>
        );
      })}
    </div>
  );
});
