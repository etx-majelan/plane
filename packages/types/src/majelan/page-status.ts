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
};
