/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// The JSON of the session routes in apps/api/plane/majelan/pages/views.py.

export type TPageStatus = "draft" | "in_review" | "changes_requested" | "approved" | "rejected";

export type TPageStatusWorkItem = {
  id: string;
  project_id: string;
  sequence_id: number;
  name: string;
  state_id: string | null;
};

/** A page's status and the work items its title names. */
export type TPageStatusDetail = {
  status: TPageStatus;
  work_items: TPageStatusWorkItem[];
};

export type TPageReviewState = "pending" | "approved" | "changes_requested";

export type TPageReviewAction =
  | "ready"
  | "approve"
  | "request_changes"
  | "re_request"
  | "draft"
  | "force_approved"
  | "force_rejected";

export type TPageReviewer = {
  id: string;
  display_name: string;
  avatar_url: string;
  state: TPageReviewState;
  reviewed_at: string | null;
  edited_since_approval: boolean;
  /** false once the reviewer left the project: still listed and removable, no longer counted */
  active: boolean;
};

/** The status detail plus the page's reviews (reviewers_detail in the API). */
export type TPageReviewersDetail = TPageStatusDetail & {
  ready_by: string | null;
  ready_at: string | null;
  forced_by: string | null;
  forced_at: string | null;
  /** the viewer is a project admin */
  can_force: boolean;
  /** in review with every reviewer approved: only open discussions hold the approval */
  held_by_threads: boolean;
  reviewers: TPageReviewer[];
};

/** A page citing a work item; `drives` when its title names the work item. */
export type TWorkItemPage = {
  id: string;
  name: string;
  status: TPageStatus;
  drives: boolean;
};

/** page status -> state id, or null for no change */
export type TPageStatusSettings = {
  state_mapping: Record<TPageStatus, string | null>;
  /** The workspace sets the mapping (INFRA-125): read-only here. */
  imposed?: boolean;
};
