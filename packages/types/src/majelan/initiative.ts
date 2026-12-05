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
