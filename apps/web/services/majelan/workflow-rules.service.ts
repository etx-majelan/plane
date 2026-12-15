/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "./error";

/** A workflow rule of a project (INFRA-131). A null trigger or condition means any, a null action means none. */
export type TWorkflowRule = {
  id: string;
  name: string;
  trigger: "state_changed" | "label_added";
  /** The new state or the added label */
  trigger_id: string | null;
  /** A work item type, or "none" for work items without one */
  type_id: string | null;
  label_id: string | null;
  state_id: string | null;
  state_target: "item" | "parent";
  assignee_id: string | null;
  add_label_id: string | null;
  /** Fields naming something the project no longer has: the rule does not run */
  missing: string[];
};

export type TWorkflowRuleInput = Omit<TWorkflowRule, "id" | "missing">;

export type TWorkflowRules = { rules: TWorkflowRule[]; types: { id: string; name: string }[] };

export class WorkflowRulesService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, projectId: string, ruleId?: string) {
    return `/api/workspaces/${workspaceSlug}/projects/${projectId}/workflow-rules/${ruleId ? `${ruleId}/` : ""}`;
  }

  async list(workspaceSlug: string, projectId: string): Promise<TWorkflowRules> {
    return this.get(this.url(workspaceSlug, projectId))
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async create(workspaceSlug: string, projectId: string, rule: TWorkflowRuleInput): Promise<TWorkflowRule> {
    return this.post(this.url(workspaceSlug, projectId), rule)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async update(workspaceSlug: string, projectId: string, ruleId: string, rule: TWorkflowRuleInput) {
    return this.put(this.url(workspaceSlug, projectId, ruleId), rule)
      .then((res) => res?.data as TWorkflowRule)
      .catch(rethrow);
  }

  async remove(workspaceSlug: string, projectId: string, ruleId: string) {
    return this.delete(this.url(workspaceSlug, projectId, ruleId)).catch(rethrow);
  }
}
