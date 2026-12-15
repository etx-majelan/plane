/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TIssuePriorities } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

// The JSON of apps/api/plane/majelan/pages/work_items.py.

export type TPageWorkItemProposal = {
  title: string;
  description_html: string;
  priority: TIssuePriorities;
  labels: string[];
  /** the work item filed from this proposal */
  issue: { id: string; key: string } | null;
};

export type TPageWorkItems = {
  /** the page is Approved and the AI agents controller is configured */
  available: boolean;
  state: "running" | "ready" | "failed" | null;
  attempt: number;
  /** what the agent is doing, while it runs */
  steps: string[];
  items: TPageWorkItemProposal[];
};

export const pageWorkItemsKey = (pageId: string) => ["MX_PAGE_WORK_ITEMS", pageId];

export class PageWorkItemsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, projectId: string, pageId: string) {
    return `/api/workspaces/${workspaceSlug}/projects/${projectId}/pages/${pageId}/work-items/`;
  }

  async getRun(workspaceSlug: string, projectId: string, pageId: string) {
    return this.get(this.url(workspaceSlug, projectId, pageId))
      .then((res) => res?.data as TPageWorkItems)
      .catch(rethrow);
  }

  /** Starts a run, or returns the one in progress. */
  async start(workspaceSlug: string, projectId: string, pageId: string) {
    return this.post(this.url(workspaceSlug, projectId, pageId), {})
      .then((res) => res?.data as TPageWorkItems)
      .catch(rethrow);
  }

  /** Files the chosen proposals of this attempt as the current user. */
  async accept(workspaceSlug: string, projectId: string, pageId: string, attempt: number, indices: number[]) {
    return this.post(`${this.url(workspaceSlug, projectId, pageId)}accept/`, { attempt, indices })
      .then((res) => res?.data as TPageWorkItems)
      .catch(rethrow);
  }
}
