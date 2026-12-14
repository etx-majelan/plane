/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { IIssueLabel } from "@plane/types";
// services
import { APIService } from "@/services/api.service";

// Workspace labels (project NULL): listed by upstream GET workspaces/<slug>/labels/, written here by admins.
export class WorkspaceLabelsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async create(workspaceSlug: string, data: Partial<IIssueLabel>): Promise<IIssueLabel> {
    return this.post(`/api/workspaces/${workspaceSlug}/majelan/labels/`, data)
      .then((res) => res?.data)
      .catch((err) => {
        throw err?.response?.data;
      });
  }

  async update(workspaceSlug: string, labelId: string, data: Partial<IIssueLabel>): Promise<IIssueLabel> {
    return this.patch(`/api/workspaces/${workspaceSlug}/majelan/labels/${labelId}/`, data)
      .then((res) => res?.data)
      .catch((err) => {
        throw err?.response?.data;
      });
  }

  async remove(workspaceSlug: string, labelId: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/majelan/labels/${labelId}/`)
      .then(() => undefined)
      .catch((err) => {
        throw err?.response?.data;
      });
  }
}
