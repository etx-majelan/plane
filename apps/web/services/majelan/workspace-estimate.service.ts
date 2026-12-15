/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TEstimateSystemKeys } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

/** The estimate imposed on every project (INFRA-125); time values are minutes. */
export type TWorkspaceEstimateValue = {
  type: TEstimateSystemKeys;
  /** The server numbers points 1..n in order; the key only identifies a row while editing. */
  points: { key?: number; value: string }[];
};

export type TWorkspaceEstimate = { estimate: TWorkspaceEstimateValue | null };

export class WorkspaceEstimateService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async retrieve(workspaceSlug: string): Promise<TWorkspaceEstimate> {
    return this.get(`/api/workspaces/${workspaceSlug}/majelan/estimate/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async update(workspaceSlug: string, estimate: TWorkspaceEstimateValue): Promise<TWorkspaceEstimate> {
    return this.patch(`/api/workspaces/${workspaceSlug}/majelan/estimate/`, { estimate })
      .then((res) => res?.data)
      .catch(rethrow);
  }
}
