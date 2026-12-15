/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TGithubAutomationEvent, TPageStatus } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

export type TWorkspaceAutomationValues = {
  archive_in: number;
  close_in: number;
  /** A cancelled workspace state, or null for each project's first cancelled state */
  close_state: string | null;
};

/** Imposed on every project (INFRA-125); mappings point at workspace states, null until the workspace sets them. */
export type TWorkspaceAutomations = {
  /** False until the workspace has states: nothing can be set before. */
  available: boolean;
  github_state_mapping: Record<TGithubAutomationEvent, string | null> | null;
  page_status_mapping: Record<TPageStatus, string | null> | null;
  automations: TWorkspaceAutomationValues | null;
};

export class WorkspaceAutomationsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async retrieve(workspaceSlug: string): Promise<TWorkspaceAutomations> {
    return this.get(`/api/workspaces/${workspaceSlug}/majelan/automations/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async update(workspaceSlug: string, data: Partial<TWorkspaceAutomations>): Promise<TWorkspaceAutomations> {
    return this.patch(`/api/workspaces/${workspaceSlug}/majelan/automations/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }
}
