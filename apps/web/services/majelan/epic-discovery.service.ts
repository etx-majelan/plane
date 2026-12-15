/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

export type TEpicDiscovery = {
  enabled: boolean;
  issue: { id: string; key: string; name: string } | null;
  page_id: string | null;
};

export const epicDiscoveryKey = (epicId: string) => ["MX_EPIC_DISCOVERY", epicId];

export class EpicDiscoveryService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, projectId: string, epicId: string) {
    return `/api/workspaces/${workspaceSlug}/projects/${projectId}/epics/${epicId}/discovery/`;
  }

  async getDiscovery(workspaceSlug: string, projectId: string, epicId: string) {
    return this.get(this.url(workspaceSlug, projectId, epicId))
      .then((res) => res?.data as TEpicDiscovery)
      .catch(rethrow);
  }

  /** On files the epic's Discovery work item once; off only records the toggle. */
  async setDiscovery(workspaceSlug: string, projectId: string, epicId: string, enabled: boolean) {
    return this.post(this.url(workspaceSlug, projectId, epicId), { enabled })
      .then((res) => res?.data as TEpicDiscovery)
      .catch(rethrow);
  }
}
