/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// The JSON of the session routes in apps/api/plane/majelan/github/views.py.

export type TGithubAutomationEvent =
  | "opened"
  | "review_requested"
  | "changes_requested"
  | "approved"
  | "merged"
  | "staging"
  | "production";

export type TGithubPullRequest = {
  id: string;
  repository: string;
  number: number;
  title: string;
  html_url: string;
  state: "draft" | "open" | "merged" | "closed";
  approved: boolean;
  checks_conclusion: "success" | "failure" | "pending" | null;
  /** names of the failing checks the base branch requires */
  failing_required_checks: string[];
  requested_reviewers: string[];
  /** reviewer login -> latest review state (APPROVED, CHANGES_REQUESTED...) */
  reviews: Record<string, string>;
  commits_count: number;
  author_login: string;
  head_ref: string;
  merged_at: string | null;
  automation: boolean;
};

export type TGithubBranch = {
  id: string;
  repository: string;
  name: string;
  html_url: string;
  automation: boolean;
};

export type TGithubCommit = {
  id: string;
  repository: string;
  sha: string;
  message: string;
  html_url: string;
  author_login: string;
  committed_at: string;
};

export type TGithubStage = {
  stage: "staging" | "production";
  environment: string;
  html_url: string;
  reached_at: string;
};

export type TGithubDevelopment = {
  configured: boolean;
  branch_suffix: string;
  pull_requests: TGithubPullRequest[];
  branches: TGithubBranch[];
  commits: TGithubCommit[];
  stages: TGithubStage[];
  // Source of the state lock (INFRA-123), or null
  state_lock: string | null;
};

export type TGithubRepository = {
  id: number;
  full_name: string;
  default_branch: string;
  private: boolean;
};

export type TGithubProjectSettings = {
  repository_ids: number[];
  state_mapping: Record<TGithubAutomationEvent, string | null>;
  /** The workspace sets the mapping (INFRA-125): read-only here. */
  state_mapping_imposed: boolean;
};
