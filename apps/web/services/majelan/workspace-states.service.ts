/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { IState } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

// The workspace state template (INFRA-125): every project holds a synced copy; empty when projects manage their own.
export class WorkspaceStatesService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async list(workspaceSlug: string): Promise<IState[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/majelan/states/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async create(workspaceSlug: string, data: Partial<IState>): Promise<IState> {
    return this.post(`/api/workspaces/${workspaceSlug}/majelan/states/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async update(workspaceSlug: string, stateId: string, data: Partial<IState>): Promise<IState> {
    return this.patch(`/api/workspaces/${workspaceSlug}/majelan/states/${stateId}/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async remove(workspaceSlug: string, stateId: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/majelan/states/${stateId}/`)
      .then(() => undefined)
      .catch(rethrow);
  }
}
