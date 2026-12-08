/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TGithubDevelopment, TGithubProjectSettings, TGithubRepository } from "@plane/types";
// services
import { APIService } from "@/services/api.service";

/** What a failed call throws: the HTTP status and the body, whose `error` is the server's reason. */
export type TGithubServiceError = { status?: number; error?: string };

/** SWR keys shared by the panel, the branch dialog and the settings page, for `mutate` after a change. */
export const githubDevelopmentKey = (issueId: string) => ["MX_GITHUB_DEVELOPMENT", issueId];
export const githubRepositoriesKey = (workspaceSlug: string) => ["MX_GITHUB_REPOSITORIES", workspaceSlug];
export const githubProjectSettingsKey = (projectId: string) => ["MX_GITHUB_PROJECT_SETTINGS", projectId];

export const rethrow = (err: { response?: { status?: number; data?: object } }): never => {
  throw { status: err?.response?.status, ...err?.response?.data } as TGithubServiceError;
};

export class GithubService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async getDevelopment(workspaceSlug: string, projectId: string, issueId: string): Promise<TGithubDevelopment> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/issues/${issueId}/development/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async createBranch(
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    data: { repository_id: number; name: string }
  ): Promise<{ name: string; html_url: string }> {
    return this.post(
      `/api/workspaces/${workspaceSlug}/projects/${projectId}/issues/${issueId}/development/branches/`,
      data
    )
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async getRepositories(workspaceSlug: string): Promise<TGithubRepository[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/github/repositories/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async getProjectSettings(workspaceSlug: string, projectId: string): Promise<TGithubProjectSettings> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/github/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async updateProjectSettings(
    workspaceSlug: string,
    projectId: string,
    data: Partial<TGithubProjectSettings>
  ): Promise<TGithubProjectSettings> {
    return this.patch(`/api/workspaces/${workspaceSlug}/projects/${projectId}/github/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }
}
