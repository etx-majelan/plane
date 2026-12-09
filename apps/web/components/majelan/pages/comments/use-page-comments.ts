/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { observable } from "mobx";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import type { EditorRefApi } from "@plane/editor";
import type { TPageCommentHandler } from "@plane/editor";
import type { TPageCommentThread } from "@plane/types";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
import { useQueryParams } from "@/hooks/use-query-params";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { PageCommentService, pageCommentThreadsKey } from "@/services/majelan/page-comments.service";
// store
import type { TPageInstance } from "@/store/pages/base-page";

export const pageCommentService = new PageCommentService();

// Same names as PAGE_NAVIGATION_PANE_TABS_QUERY_PARAM / ..._VERSION_QUERY_PARAM; importing them would loop.
export const PANE_TAB_PARAM = "paneTab";
const VERSION_PARAM = "version";
export const THREAD_PARAM = "thread";

/** The passage a user selected and is writing the first comment on; set by the editor, read by the pane. */
export const pendingComment = observable.box<{ pageId: string; from: number; to: number; text: string } | null>(null, {
  deep: false,
});

/** The page's threads. Without `refreshInterval` it only fetches once and on window focus. */
export function usePageCommentThreads(page: TPageInstance, refreshInterval?: number) {
  const { workspaceSlug, projectId } = useParams<{ workspaceSlug?: string; projectId?: string }>();
  const swr = useSWR<TPageCommentThread[], TMajelanServiceError>(
    workspaceSlug && projectId && page.id ? pageCommentThreadsKey(workspaceSlug, projectId, page.id) : null,
    () => pageCommentService.listThreads(workspaceSlug!, projectId!, page.id!),
    { refreshInterval, revalidateOnFocus: true, shouldRetryOnError: false }
  );
  return { workspaceSlug, projectId, ...swr };
}

/** What the current user may do on the page's comments; the server enforces it, the UI only hides. */
export function usePageCommentPermissions(page: TPageInstance, workspaceSlug?: string, projectId?: string) {
  const { allowPermissions } = useUserPermissions();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);
  const isMember = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT,
    workspaceSlug,
    projectId
  );
  return { isAdmin, canComment: isMember && !page.archived_at };
}

/** Thread ids carried by marks in the document, polled: the editor offers no change event for them. */
export function useDocThreadIds(editorRef: EditorRefApi | null, intervalMs: number) {
  const [ids, setIds] = useState<string[]>([]);
  const read = useCallback(() => {
    if (!editorRef) return;
    const next = editorRef.getCommentThreadIds();
    setIds((prev) => (prev.join() === next.join() ? prev : next));
  }, [editorRef]);
  useEffect(() => {
    read();
    const timer = setInterval(read, intervalMs);
    return () => clearInterval(timer);
  }, [read, intervalMs]);
  return { ids, refresh: read };
}

/** Editor side of the comments: the handler for the editor, highlights and refetch on unknown thread ids. */
export function usePageCommentEditorBinding(page: TPageInstance): TPageCommentHandler {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { updateQueryParams } = useQueryParams();
  const { data: threads, mutate } = usePageCommentThreads(page);
  const editorRef = page.editor.editorRef;
  const activeId = searchParams.get(THREAD_PARAM);
  const { ids: docIds } = useDocThreadIds(editorRef, 5000);
  const refetched = useRef(new Set<string>());

  // A selection kept in the module-level box must not outlive its page's editor.
  useEffect(() => () => pendingComment.set(null), [page.id]);

  useEffect(() => {
    if (!editorRef || !threads) return;
    editorRef.setCommentHighlights(
      threads.filter((thread) => !thread.resolved_at).map((thread) => thread.id),
      activeId
    );
  }, [editorRef, threads, activeId, docIds]);

  // A thread opened by someone else arrives as a mark first: fetch its content once per unknown id.
  useEffect(() => {
    if (!threads) return;
    const known = new Set(threads.map((thread) => thread.id));
    const unknown = docIds.filter((id) => !known.has(id) && !refetched.current.has(id));
    if (!unknown.length) return;
    unknown.forEach((id) => refetched.current.add(id));
    void mutate();
  }, [docIds, threads, mutate]);

  return useMemo(
    () => ({
      onAddComment: (selection) => {
        pendingComment.set({ pageId: page.id ?? "", ...selection });
        router.push(
          updateQueryParams({
            paramsToAdd: { [PANE_TAB_PARAM]: "comments" },
            paramsToRemove: [VERSION_PARAM, THREAD_PARAM],
          })
        );
      },
      onThreadClick: (threadId) =>
        router.push(
          updateQueryParams({
            paramsToAdd: { [PANE_TAB_PARAM]: "comments", [THREAD_PARAM]: threadId },
            paramsToRemove: [VERSION_PARAM],
          })
        ),
    }),
    [page.id, router, updateQueryParams]
  );
}
