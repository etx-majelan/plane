/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";

export type TProjectFeatures = {
  work_item_types: boolean;
  modules: boolean;
  cycles: boolean;
  views: boolean;
  pages: boolean;
  intakes: boolean;
  epics: boolean;
};

export class FeaturesService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async getProjectFeatures(workspaceSlug: string, projectId: string): Promise<TProjectFeatures> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/features/`)
      .then((res) => res?.data)
      .catch((err) => {
        throw err?.response?.data;
      });
  }

  async updateProjectFeatures(
    workspaceSlug: string,
    projectId: string,
    data: Partial<{ epics: boolean }>
  ): Promise<TProjectFeatures> {
    return this.patch(`/api/workspaces/${workspaceSlug}/projects/${projectId}/features/`, data)
      .then((res) => res?.data)
      .catch((err) => {
        throw err?.response?.data;
      });
  }
}
