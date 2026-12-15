/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TLogoProps } from "../common";

export type TInitiativeState = "DRAFT" | "PLANNED" | "ACTIVE" | "COMPLETED" | "CLOSED";

export type TProgress = {
  total: number;
  backlog: number;
  unstarted: number;
  started: number;
  completed: number;
  cancelled: number;
  completion: number;
};

// The fields of the v1 InitiativeSerializer (apps/api/plane/majelan/api/serializers.py).
export type TInitiative = {
  id: string;
  name: string;
  description: string | null;
  description_html: string;
  description_stripped: string | null;
  logo_props: TLogoProps | Record<string, never>;
  start_date: string | null;
  end_date: string | null;
  state: TInitiativeState;
  lead: string | null;
  workspace: string;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  archived_at: string | null;
  external_source: string | null;
  external_id: string | null;
  progress: TProgress;
  project_ids: string[];
  label_ids: string[];
};

export type TInitiativeLabel = {
  id: string;
  name: string;
  description: string;
  color: string;
  sort_order: number;
};

// What the v1 IssueSerializer returns (plane/api/serializers/issue.py): `state`, `assignees`, `labels`,
// not the app's `state_id`, `assignee_ids`, `label_ids`.
export type TV1WorkItem = {
  id: string;
  name: string;
  description_html: string;
  priority: "urgent" | "high" | "medium" | "low" | "none";
  state: string | null;
  parent: string | null;
  estimate_point: string | null;
  point: number | null;
  assignees: string[];
  labels: string[];
  type: string | null;
  type_id: string | null;
  start_date: string | null;
  target_date: string | null;
  sequence_id: number;
  sort_order: number;
  completed_at: string | null;
  archived_at: string | null;
  is_draft: boolean;
  external_source: string | null;
  external_id: string | null;
  project: string;
  workspace: string;
  created_at: string;
  updated_at: string;
  created_by: string | null;
  updated_by: string | null;
  deleted_at: string | null;
};

// target_month (YYYY-MM) and quarter ("Q1 2027"): INFRA-127
export type TEpicWithProgress = TV1WorkItem & {
  progress: TProgress;
  target_month: string | null;
  quarter: string | null;
};

// The fields of the v1 ProjectSerializer the web reads (it returns every Project column).
export type TV1Project = {
  id: string;
  name: string;
  identifier: string;
  description: string;
  network: number;
  workspace: string;
  project_lead: string | null;
  default_assignee: string | null;
  emoji: string | null;
  logo_props: TLogoProps | Record<string, never>;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};
