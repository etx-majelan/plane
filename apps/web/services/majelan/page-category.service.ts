/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

/** A category of the project's pages, with the pages the user can open in it (INFRA-130) */
export type TPageCategory = {
  id: string;
  name: string;
  pages: { id: string; name: string }[];
};

export const pageCategoriesKey = (projectId: string) => ["MX_PAGE_CATEGORIES", projectId];

export class PageCategoryService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, projectId: string) {
    return `/api/workspaces/${workspaceSlug}/projects/${projectId}/`;
  }

  async list(workspaceSlug: string, projectId: string) {
    return this.get(`${this.url(workspaceSlug, projectId)}page-categories/`)
      .then((res) => res?.data as TPageCategory[])
      .catch(rethrow);
  }

  async create(workspaceSlug: string, projectId: string, name: string) {
    return this.post(`${this.url(workspaceSlug, projectId)}page-categories/`, { name })
      .then((res) => res?.data as TPageCategory)
      .catch(rethrow);
  }

  async remove(workspaceSlug: string, projectId: string, categoryId: string) {
    return this.delete(`${this.url(workspaceSlug, projectId)}page-categories/${categoryId}/`).catch(rethrow);
  }

  async setPageCategory(workspaceSlug: string, projectId: string, pageId: string, categoryId: string | null) {
    return this.put(`${this.url(workspaceSlug, projectId)}pages/${pageId}/category/`, { category_id: categoryId })
      .then((res) => res?.data as { category_id: string | null })
      .catch(rethrow);
  }

  /** Tags are the page's labels: upstream's page PATCH saves them from `labels`, not `label_ids` */
  async setPageLabels(workspaceSlug: string, projectId: string, pageId: string, labelIds: string[]) {
    return this.patch(`${this.url(workspaceSlug, projectId)}pages/${pageId}/`, { labels: labelIds }).catch(rethrow);
  }
}
