/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TPageComment, TPageCommentThread } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "@/services/majelan/error";

export const pageCommentThreadsKey = (workspaceSlug: string, projectId: string, pageId: string) => [
  "MX_PAGE_COMMENT_THREADS",
  workspaceSlug,
  projectId,
  pageId,
];

export class PageCommentService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(workspaceSlug: string, projectId: string, pageId: string) {
    return `/api/workspaces/${workspaceSlug}/projects/${projectId}/pages/${pageId}/comment-threads/`;
  }

  async listThreads(workspaceSlug: string, projectId: string, pageId: string): Promise<TPageCommentThread[]> {
    return this.get(this.base(workspaceSlug, projectId, pageId))
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async createThread(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    data: { quote: string; comment_html: string }
  ): Promise<TPageCommentThread> {
    return this.post(this.base(workspaceSlug, projectId, pageId), data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async updateThread(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    threadId: string,
    data: { resolved: boolean }
  ): Promise<TPageCommentThread> {
    return this.patch(`${this.base(workspaceSlug, projectId, pageId)}${threadId}/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async deleteThread(workspaceSlug: string, projectId: string, pageId: string, threadId: string): Promise<void> {
    return this.delete(`${this.base(workspaceSlug, projectId, pageId)}${threadId}/`)
      .then(() => undefined)
      .catch(rethrow);
  }

  async createComment(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    threadId: string,
    data: { comment_html: string }
  ): Promise<TPageComment> {
    return this.post(`${this.base(workspaceSlug, projectId, pageId)}${threadId}/comments/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async updateComment(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    threadId: string,
    commentId: string,
    data: { comment_html: string }
  ): Promise<TPageComment> {
    return this.patch(`${this.base(workspaceSlug, projectId, pageId)}${threadId}/comments/${commentId}/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async deleteComment(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    threadId: string,
    commentId: string
  ): Promise<void> {
    return this.delete(`${this.base(workspaceSlug, projectId, pageId)}${threadId}/comments/${commentId}/`)
      .then(() => undefined)
      .catch(rethrow);
  }
}
