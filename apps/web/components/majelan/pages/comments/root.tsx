/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { useRouter, useSearchParams } from "next/navigation";
// plane imports
import { ScrollArea } from "@makeplane/propel/components/scroll-area";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
// hooks
import { useUser } from "@/hooks/store/user";
import { useQueryParams } from "@/hooks/use-query-params";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
// store
import type { TPageInstance } from "@/store/pages/base-page";
// local imports
import { PageCommentComposer } from "./composer";
import { PageCommentThread } from "./thread";
import type { TPageCommentContext } from "./thread";
import {
  THREAD_PARAM,
  pageCommentService,
  pendingComment,
  useDocThreadIds,
  usePageCommentPermissions,
  usePageCommentThreads,
} from "./use-page-comments";

/** Number of open threads, for the tab label; it shares the fetch of the pane and of the editor. */
export function useOpenThreadCount(page: TPageInstance) {
  const { data } = usePageCommentThreads(page);
  return data?.filter((thread) => !thread.resolved_at).length ?? 0;
}

export const PageCommentsPanel = observer(function PageCommentsPanel({ page }: { page: TPageInstance }) {
  const { t } = useTranslation();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { updateQueryParams } = useQueryParams();
  const { data: currentUser } = useUser();
  const { workspaceSlug, projectId, data: threads, error, mutate } = usePageCommentThreads(page, 30000);
  const { isAdmin, canComment } = usePageCommentPermissions(page, workspaceSlug, projectId);
  const editorRef = page.editor.editorRef;
  const { ids: docIds, refresh: refreshDocIds } = useDocThreadIds(editorRef, 2000);
  const [showResolved, setShowResolved] = useState(false);
  const scrolledTo = useRef<string | null>(null);
  const activeId = searchParams.get(THREAD_PARAM);
  const pending = pendingComment.get();

  const select = (threadId: string) => router.replace(updateQueryParams({ paramsToAdd: { [THREAD_PARAM]: threadId } }));

  // Scroll to the passage once per selected thread, as soon as the document carries its mark.
  useEffect(() => {
    if (!activeId || !editorRef || scrolledTo.current === activeId || !docIds.includes(activeId)) return;
    scrolledTo.current = activeId;
    editorRef.scrollToCommentThread(activeId);
  }, [activeId, editorRef, docIds]);

  if (!workspaceSlug || !projectId || !page.id) return null;

  const context: TPageCommentContext = {
    workspaceSlug,
    projectId,
    pageId: page.id,
    canComment,
    isAdmin,
    isPageOwner: page.isCurrentUserOwner,
    currentUserId: currentUser?.id,
    refresh: () => mutate(),
  };

  const open = (threads ?? []).filter((thread) => !thread.resolved_at);
  const inDocument = docIds.flatMap((id) => open.filter((thread) => thread.id === id));
  const removed = open.filter((thread) => !docIds.includes(thread.id));
  const resolved = (threads ?? []).filter((thread) => thread.resolved_at);
  const range = pending && pending.pageId === page.id ? pending : null;

  const createThread = async (html: string) => {
    if (!range) return false;
    try {
      const thread = await pageCommentService.createThread(workspaceSlug, projectId, page.id!, {
        quote: range.text,
        comment_html: html,
      });
      // The thread is in the list before the mark is, so the editor never sees an unknown id.
      await mutate((current) => [...(current ?? []), thread], { revalidate: false });
      if (!editorRef?.setCommentMark(thread.id, { from: range.from, to: range.to }))
        setToast({ type: "error", title: t("common.error.label"), message: t("page_comments.passage_lost") });
      refreshDocIds();
      pendingComment.set(null);
      select(thread.id);
      return true;
    } catch (err) {
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: (err as TMajelanServiceError)?.error ?? t("page_comments.failed"),
      });
      return false;
    }
  };

  const renderThreads = (list: typeof open) =>
    list.map((thread) => (
      <PageCommentThread
        key={thread.id}
        thread={thread}
        context={context}
        isActive={thread.id === activeId}
        onSelect={select}
      />
    ));

  return (
    <div className="flex size-full flex-col overflow-hidden">
      <ScrollArea orientation="vertical">
        <div className="flex flex-col gap-3 px-4">
          {range && canComment && (
            <div className="flex flex-col gap-2 rounded-md border border-accent-strong p-3">
              <p className="line-clamp-3 border-l-2 border-strong pl-2 text-body-xs-regular text-secondary">
                {range.text}
              </p>
              <PageCommentComposer
                workspaceSlug={workspaceSlug}
                projectId={projectId}
                id={`new_${page.id}`}
                placeholder={t("page_comments.new_placeholder")}
                submitLabel={t("common.comment")}
                onSubmit={createThread}
                onCancel={() => pendingComment.set(null)}
              />
            </div>
          )}
          {error && <p className="text-body-xs-regular text-danger-primary">{t("page_comments.load_failed")}</p>}
          {threads && !open.length && !resolved.length && !range && (
            <p className="text-body-xs-regular text-tertiary">{t("page_comments.empty")}</p>
          )}
          {renderThreads(inDocument)}
          {!!removed.length && (
            <>
              <p className="mt-2 text-body-xs-medium text-tertiary">{t("page_comments.removed_passage")}</p>
              {renderThreads(removed)}
            </>
          )}
          {!!resolved.length && (
            <>
              <button
                type="button"
                className="mt-2 text-left text-body-xs-medium text-tertiary"
                aria-expanded={showResolved}
                onClick={() => setShowResolved((value) => !value)}
              >
                {t("page_comments.resolved_section")} ({resolved.length})
              </button>
              {showResolved && renderThreads(resolved)}
            </>
          )}
        </div>
      </ScrollArea>
    </div>
  );
});
