/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams, useRouter } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
// plane imports
import { Avatar } from "@makeplane/propel/components/avatar";
import { Popover, PopoverContent, PopoverTrigger } from "@makeplane/propel/components/popover";
import { Button as ButtonElement } from "@makeplane/propel/elements/button";
import {
  CircleOutline,
  CloseCircleOutline,
  CloseOutline,
  MembersOutline,
  TickCircleOutline,
} from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TPageReviewAction, TPageReviewersDetail, TPageReviewState } from "@plane/types";
import { cn, getFileURL } from "@plane/utils";
// components
import { MemberSelect } from "@/components/dropdowns/member/member-select";
// hooks
import { useUser } from "@/hooks/store/user";
import useDebounce from "@/hooks/use-debounce";
import { useQueryParams } from "@/hooks/use-query-params";
// local imports
import { PANE_TAB_PARAM } from "./comments/use-page-comments";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { PageStatusService, isPageReviewKey, pageReviewersKey } from "@/services/majelan/page-status.service";
// store
import type { TPageInstance } from "@/store/pages/base-page";

const pageStatusService = new PageStatusService();

const STATE_ICON: Record<TPageReviewState, { Icon: typeof CircleOutline; className: string }> = {
  pending: { Icon: CircleOutline, className: "text-tertiary" },
  approved: { Icon: TickCircleOutline, className: "text-success-primary" },
  changes_requested: { Icon: CloseCircleOutline, className: "text-danger-primary" },
};

/** The page's reviews, keyed on the title on screen like the status; shared by the popover and the status menu. */
export function usePageReviewers(page: TPageInstance) {
  const { workspaceSlug, projectId } = useParams<{ workspaceSlug?: string; projectId?: string }>();
  const title = useDebounce(page.name, 1000);
  return useSWR<TPageReviewersDetail, TMajelanServiceError>(
    workspaceSlug && projectId && page.id ? [...pageReviewersKey(page.id), title] : null,
    () => pageStatusService.getReviewers(workspaceSlug!, projectId!, page.id!, title),
    { shouldRetryOnError: false, revalidateOnFocus: false, keepPreviousData: true }
  );
}

/** Reviewers of a page and the review actions the viewer may take; hidden outside a project and on any error (guests). */
export const PageReviewersControl = observer(function PageReviewersControl({ page }: { page: TPageInstance }) {
  const { workspaceSlug, projectId } = useParams<{ workspaceSlug?: string; projectId?: string }>();
  const { t } = useTranslation();
  const router = useRouter();
  const { updateQueryParams } = useQueryParams();
  const { mutate: mutateKey } = useSWRConfig();
  const { data: currentUser } = useUser();
  const { data, error, mutate } = usePageReviewers(page);

  if (!workspaceSlug || !projectId || !page.id || error || !data) return null;

  const run = (call: Promise<TPageReviewersDetail>) =>
    call
      .then((detail) => {
        void mutate(detail, { revalidate: false });
        // the badge in the status control follows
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
            : (err?.error ?? t("page_reviews.failed")),
        });
        void mutateKey(isPageReviewKey(page.id!));
      });

  const act = (action: TPageReviewAction) =>
    run(pageStatusService.reviewAction(workspaceSlug, projectId, page.id!, action, page.name));

  const { reviewers, status } = data;
  const mine = reviewers.find((reviewer) => reviewer.id === currentUser?.id && reviewer.active);
  const hasActive = reviewers.some((reviewer) => reviewer.active);
  const final = status === "approved" || status === "rejected";
  const editable = !page.archived_at;
  const reviewing = status === "in_review" || status === "changes_requested";

  const actions: { action: TPageReviewAction; label: string; variant: "primary" | "secondary" | "danger-outline" }[] =
    [];
  if (status === "draft") actions.push({ action: "ready", label: t("page_reviews.ready"), variant: "primary" });
  if (mine && reviewing) {
    if (mine.state !== "approved")
      actions.push({ action: "approve", label: t("page_reviews.approve"), variant: "primary" });
    if (mine.state !== "changes_requested")
      actions.push({ action: "request_changes", label: t("page_reviews.request_changes"), variant: "secondary" });
  }
  if (status === "changes_requested")
    actions.push({ action: "re_request", label: t("page_reviews.re_request"), variant: "secondary" });
  if (data.can_force && reviewing) {
    actions.push({ action: "force_approved", label: t("page_reviews.force_approved"), variant: "secondary" });
    actions.push({ action: "force_rejected", label: t("page_reviews.force_rejected"), variant: "danger-outline" });
  }
  if (status !== "draft") actions.push({ action: "draft", label: t("page_reviews.draft"), variant: "secondary" });

  return (
    <Popover>
      <PopoverTrigger
        render={<ButtonElement variant="ghost" size="sm" stretch="auto" aria-label={t("page_reviews.label")} />}
      >
        {reviewers.length ? (
          <span className="flex items-center gap-1.5">
            {reviewers.map((reviewer) => {
              const { Icon, className } = STATE_ICON[reviewer.state];
              return (
                <span key={reviewer.id} className={cn("relative", !reviewer.active && "opacity-50")}>
                  <Avatar size="xs" src={getFileURL(reviewer.avatar_url)} alt={reviewer.display_name} />
                  <Icon className={cn("absolute -right-1 -bottom-1 size-3 rounded-full bg-surface-1", className)} />
                </span>
              );
            })}
          </span>
        ) : (
          <span className="flex items-center gap-1">
            <MembersOutline className="size-4" />
            {t("page_reviews.label")}
          </span>
        )}
      </PopoverTrigger>
      <PopoverContent variant="rich" side="bottom" align="end">
        <div className="flex w-72 flex-col gap-2">
          <p className="text-caption-sm-semibold text-tertiary">{t("page_reviews.label")}</p>
          {reviewers.map((reviewer) => {
            const { Icon, className } = STATE_ICON[reviewer.state];
            return (
              <div key={reviewer.id} className={cn("group flex items-center gap-2", !reviewer.active && "opacity-50")}>
                <Avatar size="sm" src={getFileURL(reviewer.avatar_url)} alt={reviewer.display_name} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-body-xs-medium text-primary">{reviewer.display_name}</p>
                  <p className="flex items-center gap-1 text-caption-sm-regular text-tertiary">
                    <Icon className={cn("size-3", className)} />
                    {t(`page_reviews.state.${reviewer.state}`)}
                    {!reviewer.active && ` · ${t("page_reviews.left_project")}`}
                  </p>
                  {reviewer.edited_since_approval && (
                    <p className="text-caption-sm-regular text-warning-primary">
                      {t("page_reviews.edited_since_approval")}
                    </p>
                  )}
                </div>
                {editable && !final && (
                  <button
                    type="button"
                    aria-label={t("page_reviews.remove")}
                    className="hidden shrink-0 text-tertiary group-hover:block hover:text-primary"
                    onClick={() =>
                      void run(
                        pageStatusService.removeReviewer(workspaceSlug, projectId, page.id!, reviewer.id, page.name)
                      )
                    }
                  >
                    <CloseOutline className="size-4" />
                  </button>
                )}
              </div>
            );
          })}
          {editable && !final && (
            <MemberSelect
              value=""
              onChange={(id) =>
                id && void run(pageStatusService.addReviewer(workspaceSlug, projectId, page.id!, id, page.name))
              }
              multiple={false}
              projectId={projectId}
              excludeIds={reviewers.map((reviewer) => reviewer.id)}
              placeholder={t("page_reviews.add")}
              variant="pill-sm"
            />
          )}
          {data.held_by_threads && (
            <p className="text-caption-sm-regular text-warning-primary">{t("page_reviews.held_by_threads")}</p>
          )}
          {status === "draft" && !hasActive && (
            <p className="text-caption-sm-regular text-tertiary">{t("page_reviews.add_first")}</p>
          )}
          {editable && (
            <div className="flex flex-wrap gap-1.5">
              {actions.map(({ action, label, variant }) => (
                <ButtonElement
                  key={action}
                  size="sm"
                  stretch="auto"
                  variant={variant}
                  disabled={action === "ready" && !hasActive}
                  onClick={() => void act(action)}
                >
                  {label}
                </ButtonElement>
              ))}
            </div>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
});
