/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TProjectLabel } from "@plane/i18n";
// services
import { APIService } from "@/services/api.service";

// The workspace's word for "project" (INFRA-134): read by every member, written by admins.
export class ProjectLabelService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async retrieve(workspaceSlug: string): Promise<TProjectLabel> {
    return this.get(`/api/workspaces/${workspaceSlug}/majelan/project-label/`)
      .then((res) => res?.data?.label ?? {})
      .catch((err) => {
        throw err?.response?.data;
      });
  }

  async update(workspaceSlug: string, label: TProjectLabel): Promise<TProjectLabel> {
    return this.put(`/api/workspaces/${workspaceSlug}/majelan/project-label/`, { label })
      .then((res) => res?.data?.label ?? {})
      .catch((err) => {
        throw err?.response?.data;
      });
  }
}
