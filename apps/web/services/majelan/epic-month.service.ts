/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

export type TEpicMonth = {
  /** YYYY-MM */
  month: string | null;
  /** "Q1 2027", from the month, else the start date, else the due date */
  quarter: string | null;
  /** the project's monthly cycle for that month (INFRA-126), once created */
  cycle: { id: string; name: string } | null;
};

export const epicMonthKey = (epicId: string) => ["MX_EPIC_MONTH", epicId];

export class EpicMonthService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, projectId: string, epicId: string) {
    return `/api/workspaces/${workspaceSlug}/projects/${projectId}/epics/${epicId}/target-month/`;
  }

  async getMonth(workspaceSlug: string, projectId: string, epicId: string) {
    return this.get(this.url(workspaceSlug, projectId, epicId))
      .then((res) => res?.data as TEpicMonth)
      .catch(rethrow);
  }

  async setMonth(workspaceSlug: string, projectId: string, epicId: string, month: string | null) {
    return this.post(this.url(workspaceSlug, projectId, epicId), { month })
      .then((res) => res?.data as TEpicMonth)
      .catch(rethrow);
  }
}
