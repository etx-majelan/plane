/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TInitiative, TInitiativeLabel, TV1Project, TV1WorkItem } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { fetchAll } from "./fetch-all";

export class InitiativeService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, path = "") {
    return `/api/workspaces/${workspaceSlug}/initiatives/${path}`;
  }

  private async send<T>(promise: Promise<{ data: T }>): Promise<T> {
    return promise
      .then((res) => res?.data)
      .catch((err) => {
        throw err?.response?.data;
      });
  }

  async list(workspaceSlug: string, params?: { work_item?: string }): Promise<TInitiative[]> {
    return fetchAll(this, this.url(workspaceSlug), params);
  }

  async retrieve(workspaceSlug: string, initiativeId: string): Promise<TInitiative> {
    return this.send(this.get(this.url(workspaceSlug, `${initiativeId}/`)));
  }

  async create(workspaceSlug: string, data: Partial<TInitiative>): Promise<TInitiative> {
    return this.send(this.post(this.url(workspaceSlug), data));
  }

  async update(workspaceSlug: string, initiativeId: string, data: Partial<TInitiative>): Promise<TInitiative> {
    return this.send(this.patch(this.url(workspaceSlug, `${initiativeId}/`), data));
  }

  async destroy(workspaceSlug: string, initiativeId: string): Promise<void> {
    return this.send(this.delete(this.url(workspaceSlug, `${initiativeId}/`)));
  }

  async listLabels(workspaceSlug: string): Promise<TInitiativeLabel[]> {
    return fetchAll(this, this.url(workspaceSlug, "labels/"));
  }

  async createLabel(workspaceSlug: string, data: Partial<TInitiativeLabel>): Promise<TInitiativeLabel> {
    return this.send(this.post(this.url(workspaceSlug, "labels/"), data));
  }

  // The links route only adds (POST, non-empty list) and removes (DELETE), so a replace is sent as both.
  async setLabels(workspaceSlug: string, initiativeId: string, labelIds: string[]): Promise<void> {
    const url = this.url(workspaceSlug, `${initiativeId}/labels/`);
    const { label_ids: current } = await this.retrieve(workspaceSlug, initiativeId);
    const removed = current.filter((id) => !labelIds.includes(id));
    const added = labelIds.filter((id) => !current.includes(id));
    if (removed.length) await this.send(this.delete(url, { label_ids: removed }));
    if (added.length) await this.send(this.post(url, { label_ids: added }));
  }

  async listProjects(workspaceSlug: string, initiativeId: string): Promise<TV1Project[]> {
    return fetchAll(this, this.url(workspaceSlug, `${initiativeId}/projects/`));
  }

  async addProjects(workspaceSlug: string, initiativeId: string, projectIds: string[]): Promise<TV1Project[]> {
    return this.send(this.post(this.url(workspaceSlug, `${initiativeId}/projects/`), { project_ids: projectIds }));
  }

  async removeProjects(workspaceSlug: string, initiativeId: string, projectIds: string[]): Promise<void> {
    return this.send(this.delete(this.url(workspaceSlug, `${initiativeId}/projects/`), { project_ids: projectIds }));
  }

  async listWorkItems(workspaceSlug: string, initiativeId: string): Promise<TV1WorkItem[]> {
    return fetchAll(this, this.url(workspaceSlug, `${initiativeId}/work-items/`));
  }

  // The same links as listWorkItems, filtered to epics: the v1 payload carries no epic flag.
  async listEpics(workspaceSlug: string, initiativeId: string): Promise<TV1WorkItem[]> {
    return fetchAll(this, this.url(workspaceSlug, `${initiativeId}/epics/`));
  }

  async addWorkItems(workspaceSlug: string, initiativeId: string, workItemIds: string[]): Promise<TV1WorkItem[]> {
    return this.send(this.post(this.url(workspaceSlug, `${initiativeId}/work-items/`), { work_item_ids: workItemIds }));
  }

  async removeWorkItems(workspaceSlug: string, initiativeId: string, workItemIds: string[]): Promise<void> {
    return this.send(
      this.delete(this.url(workspaceSlug, `${initiativeId}/work-items/`), { work_item_ids: workItemIds })
    );
  }
}
