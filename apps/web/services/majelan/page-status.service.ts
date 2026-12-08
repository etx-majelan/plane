/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TPageStatus, TPageStatusDetail, TPageStatusSettings, TWorkItemPage } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "@/services/majelan/error";

/** SWR keys shared by the page header, the work item's Pages section and the settings page. */
export const pageStatusKey = (pageId: string) => ["MX_PAGE_STATUS", pageId];
export const workItemPagesKey = (issueId: string) => ["MX_WORK_ITEM_PAGES", issueId];
export const pageStatusSettingsKey = (projectId: string) => ["MX_PAGE_STATUS_SETTINGS", projectId];

export class PageStatusService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  /** `title`: the one on screen, which Plane saves a few seconds after typing; the stored one when left out. */
  async getStatus(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    title?: string
  ): Promise<TPageStatusDetail> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/pages/${pageId}/status/`, {
      params: { title },
    })
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async updateStatus(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    status: TPageStatus,
    title?: string
  ): Promise<TPageStatusDetail> {
    return this.patch(`/api/workspaces/${workspaceSlug}/projects/${projectId}/pages/${pageId}/status/`, {
      status,
      title,
    })
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async getWorkItemPages(workspaceSlug: string, projectId: string, issueId: string): Promise<TWorkItemPage[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/issues/${issueId}/pages/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async getSettings(workspaceSlug: string, projectId: string): Promise<TPageStatusSettings> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/page-status/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async updateSettings(
    workspaceSlug: string,
    projectId: string,
    data: TPageStatusSettings
  ): Promise<TPageStatusSettings> {
    return this.patch(`/api/workspaces/${workspaceSlug}/projects/${projectId}/page-status/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }
}
