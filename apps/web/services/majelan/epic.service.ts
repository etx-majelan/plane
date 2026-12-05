/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TIssue, TProgress } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { fetchAll } from "./fetch-all";

export class EpicService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async listWithProgress(workspaceSlug: string, projectId: string): Promise<(TIssue & { progress: TProgress })[]> {
    return fetchAll(this, `/api/workspaces/${workspaceSlug}/projects/${projectId}/epics-progress/`);
  }

  async switchType(
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    isEpic: boolean
  ): Promise<{ id: string; type_id: string | null; is_epic: boolean }> {
    return this.patch(`/api/workspaces/${workspaceSlug}/projects/${projectId}/issues/${issueId}/type/`, {
      is_epic: isEpic,
    })
      .then((res) => res?.data)
      .catch((err) => {
        throw err?.response?.data;
      });
  }
}
