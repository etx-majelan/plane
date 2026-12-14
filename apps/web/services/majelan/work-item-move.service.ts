/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

export type TWorkItemMoveResult = { id: string; project_id: string; key: string; old_key: string };

export class WorkItemMoveService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async move(workspaceSlug: string, projectId: string, issueId: string, targetProjectId: string) {
    return this.post(`/api/workspaces/${workspaceSlug}/projects/${projectId}/issues/${issueId}/move/`, {
      project_id: targetProjectId,
    })
      .then((res) => res?.data as TWorkItemMoveResult)
      .catch(rethrow);
  }
}
