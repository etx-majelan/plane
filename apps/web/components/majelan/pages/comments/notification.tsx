/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useTranslation } from "@plane/i18n";
import type { TNotification } from "@plane/types";
import { cn } from "@plane/utils";
import { PANE_TAB_PARAM, THREAD_PARAM } from "./use-page-comments";

/** Deep link to the thread a page comment notification is about. */
export function getPageCommentNotificationHref(workspaceSlug: string, notification: TNotification) {
  const { page, page_comment } = notification.data ?? {};
  const projectId = page?.project_id ?? notification.project;
  if (!page?.id || !projectId) return undefined;
  const params = new URLSearchParams({ [PANE_TAB_PARAM]: "comments" });
  if (page_comment?.thread_id) params.set(THREAD_PARAM, page_comment.thread_id);
  return `/${workspaceSlug}/projects/${projectId}/pages/${page.id}/?${params.toString()}`;
}

/** Link to the page a review notification is about. */
export function getPageReviewNotificationHref(workspaceSlug: string, notification: TNotification) {
  const { page } = notification.data ?? {};
  const projectId = page?.project_id ?? notification.project;
  if (!page?.id || !projectId) return undefined;
  return `/${workspaceSlug}/projects/${projectId}/pages/${page.id}/`;
}

/** Card text of a page comment notification: who, what they did, and the quoted passage. */
export function PageCommentNotificationContent({
  notification,
  isUnread,
}: {
  notification: TNotification;
  isUnread: boolean;
}) {
  const { t } = useTranslation();
  const { triggered_by_details: triggeredBy, data } = notification;
  const verb = data?.page_comment?.verb ?? "created";
  const name = triggeredBy?.is_bot ? triggeredBy.first_name : triggeredBy?.display_name;
  return (
    <>
      <span className={cn("text-primary", isUnread ? "font-semibold" : "font-medium")}>
        {name || t("page_comments.unknown_author")}{" "}
      </span>
      <span className="text-tertiary">{t(`page_comments.notification.${verb}`)}</span>
      {data?.page_comment?.quote && <span className="text-tertiary"> “{data.page_comment.quote}”</span>}
    </>
  );
}

/** Card text of a page review notification: who, and what happened to the review. */
export function PageReviewNotificationContent({
  notification,
  isUnread,
}: {
  notification: TNotification;
  isUnread: boolean;
}) {
  const { t } = useTranslation();
  const { triggered_by_details: triggeredBy, data } = notification;
  const verb = data?.page_review?.verb ?? "review_requested";
  const name = triggeredBy?.is_bot ? triggeredBy.first_name : triggeredBy?.display_name;
  return (
    <>
      <span className={cn("text-primary", isUnread ? "font-semibold" : "font-medium")}>
        {name || t("page_comments.unknown_author")}{" "}
      </span>
      <span className="text-tertiary">{t(`page_reviews.notification.${verb}`)}</span>
    </>
  );
}
