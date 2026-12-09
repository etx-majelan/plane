/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { MoreHorizontalOutline } from "@makeplane/propel/icons";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TPageComment, TPageCommentThread } from "@plane/types";
import { calculateTimeAgo, cn } from "@plane/utils";
// components
import { LiteTextEditor } from "@/components/editor/lite-text";
// hooks
import { useMember } from "@/hooks/store/use-member";
import { useWorkspace } from "@/hooks/store/use-workspace";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
// local imports
import { PageCommentComposer } from "./composer";
import { pageCommentService } from "./use-page-comments";

export type TPageCommentContext = {
  workspaceSlug: string;
  projectId: string;
  pageId: string;
  canComment: boolean;
  isAdmin: boolean;
  isPageOwner: boolean;
  currentUserId: string | undefined;
  /** Refetches the thread list. */
  refresh: () => Promise<unknown>;
};

type Props = {
  thread: TPageCommentThread;
  context: TPageCommentContext;
  isActive: boolean;
  /** The passage is gone from the document, so there is nothing to scroll to. */
  isRemoved?: boolean;
  onSelect: (threadId: string) => void;
};

function CommentItem(props: {
  comment: TPageComment;
  isFirst: boolean;
  thread: TPageCommentThread;
  context: TPageCommentContext;
}) {
  const { comment, isFirst, thread, context } = props;
  const { t } = useTranslation();
  const { getUserDetails } = useMember();
  const workspaceId = useWorkspace().getWorkspaceBySlug(context.workspaceSlug)?.id ?? "";
  const [isEditing, setIsEditing] = useState(false);
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const isOwn = !!context.currentUserId && comment.created_by === context.currentUserId;
  const canEdit = context.canComment && isOwn;
  const canDelete = context.canComment && (isOwn || context.isAdmin);
  const author = getUserDetails(comment.created_by ?? "")?.display_name ?? t("page_comments.unknown_author");

  const fail = (err: TMajelanServiceError) => {
    setToast({ type: "error", title: t("common.error.label"), message: err?.error ?? t("page_comments.failed") });
  };

  const save = (html: string) =>
    pageCommentService
      .updateComment(context.workspaceSlug, context.projectId, context.pageId, thread.id, comment.id, {
        comment_html: html,
      })
      .then(() => context.refresh())
      .then(() => {
        setIsEditing(false);
        return true;
      })
      .catch((err: TMajelanServiceError) => {
        fail(err);
        return false;
      });

  // The first comment is the thread: the server drops the thread with it, so delete the thread itself.
  const remove = () => {
    setIsDeleting(true);
    const request = isFirst
      ? pageCommentService.deleteThread(context.workspaceSlug, context.projectId, context.pageId, thread.id)
      : pageCommentService.deleteComment(
          context.workspaceSlug,
          context.projectId,
          context.pageId,
          thread.id,
          comment.id
        );
    return request
      .then(() => context.refresh())
      .then(() => setIsDeleteOpen(false))
      .catch(fail)
      .finally(() => setIsDeleting(false));
  };

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0 text-body-xs-medium text-primary">
          <span className="truncate">{author}</span>
          <span className="ml-1.5 text-body-xs-regular text-tertiary">
            {calculateTimeAgo(comment.created_at)}
            {comment.edited_at && ` · ${t("edited")}`}
          </span>
        </div>
        {(canEdit || canDelete) && !isEditing && (
          <Menu>
            <MenuTrigger
              render={
                <IconButton
                  variant="ghost"
                  size="sm"
                  icon={<Icon icon={MoreHorizontalOutline} />}
                  aria-label={t("page_comments.actions")}
                />
              }
            />
            <MenuContent side="bottom" align="end">
              {canEdit && <MenuItem label={t("edit")} onClick={() => setIsEditing(true)} />}
              {canDelete && <MenuItem label={t("delete")} onClick={() => setIsDeleteOpen(true)} />}
            </MenuContent>
          </Menu>
        )}
      </div>
      {isEditing ? (
        <PageCommentComposer
          workspaceSlug={context.workspaceSlug}
          projectId={context.projectId}
          id={`edit_${comment.id}`}
          placeholder={t("page_comments.new_placeholder")}
          submitLabel={t("update")}
          initialValue={comment.comment_html}
          onSubmit={save}
          onCancel={() => setIsEditing(false)}
        />
      ) : (
        <LiteTextEditor
          editable={false}
          id={comment.id}
          initialValue={comment.comment_html}
          workspaceId={workspaceId}
          workspaceSlug={context.workspaceSlug}
          projectId={context.projectId}
          containerClassName="p-0!"
          displayConfig={{ fontSize: "small-font" }}
          parentClassName="border-none"
        />
      )}
      <ConfirmDialog
        isOpen={isDeleteOpen}
        handleClose={() => setIsDeleteOpen(false)}
        handleSubmit={remove}
        isSubmitting={isDeleting}
        title={t(isFirst ? "page_comments.delete_thread" : "page_comments.delete_comment")}
        content={t(isFirst ? "page_comments.delete_thread_confirm" : "page_comments.delete_comment_confirm")}
      />
    </div>
  );
}

/** One thread of the pane: its quote, its comments, a reply box when active, Resolve or Reopen. */
export const PageCommentThread = observer(function PageCommentThread(props: Props) {
  const { thread, context, isActive, isRemoved, onSelect } = props;
  const { t } = useTranslation();
  const isResolved = !!thread.resolved_at;
  const canResolve =
    context.canComment &&
    (context.isAdmin ||
      context.isPageOwner ||
      (!!context.currentUserId && thread.created_by === context.currentUserId));

  const setResolved = (resolved: boolean) =>
    pageCommentService
      .updateThread(context.workspaceSlug, context.projectId, context.pageId, thread.id, { resolved })
      .then(() => context.refresh())
      .catch((err: TMajelanServiceError) =>
        setToast({ type: "error", title: t("common.error.label"), message: err?.error ?? t("page_comments.failed") })
      );

  const reply = (html: string) =>
    pageCommentService
      .createComment(context.workspaceSlug, context.projectId, context.pageId, thread.id, { comment_html: html })
      .then(() => context.refresh())
      .then(() => true)
      .catch((err: TMajelanServiceError) => {
        setToast({ type: "error", title: t("common.error.label"), message: err?.error ?? t("page_comments.failed") });
        return false;
      });

  return (
    <div
      id={`page-comment-thread-${thread.id}`}
      className={cn("flex flex-col gap-2 rounded-md border border-subtle p-3", {
        "border-accent-strong": isActive,
        "opacity-70": isResolved && !isActive,
      })}
    >
      <button
        type="button"
        disabled={isRemoved}
        onClick={() => onSelect(thread.id)}
        className="line-clamp-2 border-l-2 border-strong pl-2 text-left text-body-xs-regular text-secondary"
      >
        {thread.quote}
      </button>
      {thread.comments.map((comment, index) => (
        <CommentItem key={comment.id} comment={comment} isFirst={index === 0} thread={thread} context={context} />
      ))}
      {context.canComment && !isResolved && isActive && (
        <PageCommentComposer
          workspaceSlug={context.workspaceSlug}
          projectId={context.projectId}
          id={`reply_${thread.id}`}
          placeholder={t("page_comments.reply_placeholder")}
          submitLabel={t("common.comment")}
          onSubmit={reply}
        />
      )}
      {canResolve && (
        <div className="flex justify-end">
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label={t(isResolved ? "page_comments.reopen" : "page_comments.resolve")}
            onClick={() => void setResolved(!isResolved)}
          />
        </div>
      )}
    </div>
  );
});
