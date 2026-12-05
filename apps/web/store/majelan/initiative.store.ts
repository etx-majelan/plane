/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { orderBy, set, unset } from "lodash-es";
import { action, computed, makeObservable, observable, runInAction } from "mobx";
import { computedFn } from "mobx-utils";
// plane imports
import type { TInitiative, TInitiativeLabel } from "@plane/types";
// services
import { InitiativeService } from "@/services/majelan/initiative.service";

export interface IInitiativeStore {
  // observables
  initiativeMap: Record<string, TInitiative>;
  labelMap: Record<string, TInitiativeLabel>;
  // computed
  workspaceInitiativeIds: string[];
  // computed actions
  getInitiativeById: (initiativeId: string) => TInitiative | undefined;
  // actions
  fetchInitiatives: (workspaceSlug: string) => Promise<TInitiative[]>;
  fetchInitiative: (workspaceSlug: string, initiativeId: string) => Promise<TInitiative>;
  createInitiative: (workspaceSlug: string, data: Partial<TInitiative>) => Promise<TInitiative>;
  updateInitiative: (workspaceSlug: string, initiativeId: string, data: Partial<TInitiative>) => Promise<TInitiative>;
  deleteInitiative: (workspaceSlug: string, initiativeId: string) => Promise<void>;
  fetchLabels: (workspaceSlug: string) => Promise<TInitiativeLabel[]>;
}

export class InitiativeStore implements IInitiativeStore {
  initiativeMap: Record<string, TInitiative> = {};
  labelMap: Record<string, TInitiativeLabel> = {};
  initiativeService = new InitiativeService();

  constructor() {
    makeObservable(this, {
      initiativeMap: observable,
      labelMap: observable,
      workspaceInitiativeIds: computed,
      fetchInitiatives: action,
      fetchInitiative: action,
      createInitiative: action,
      updateInitiative: action,
      deleteInitiative: action,
      fetchLabels: action,
    });
  }

  // The API does not expose sort_order: newest first, the server's list order.
  get workspaceInitiativeIds() {
    return orderBy(Object.values(this.initiativeMap), "created_at", "desc").map((initiative) => initiative.id);
  }

  getInitiativeById = computedFn((initiativeId: string) => this.initiativeMap[initiativeId]);

  fetchInitiatives = async (workspaceSlug: string) => {
    const initiatives = await this.initiativeService.list(workspaceSlug);
    // Replaced, not merged: the map holds one workspace and drops deleted initiatives.
    runInAction(() => {
      this.initiativeMap = Object.fromEntries(initiatives.map((initiative) => [initiative.id, initiative]));
    });
    return initiatives;
  };

  fetchInitiative = async (workspaceSlug: string, initiativeId: string) => {
    const initiative = await this.initiativeService.retrieve(workspaceSlug, initiativeId);
    runInAction(() => set(this.initiativeMap, initiativeId, initiative));
    return initiative;
  };

  createInitiative = async (workspaceSlug: string, data: Partial<TInitiative>) => {
    const initiative = await this.initiativeService.create(workspaceSlug, data);
    runInAction(() => set(this.initiativeMap, initiative.id, initiative));
    return initiative;
  };

  updateInitiative = async (workspaceSlug: string, initiativeId: string, data: Partial<TInitiative>) => {
    const initiative = await this.initiativeService.update(workspaceSlug, initiativeId, data);
    runInAction(() => set(this.initiativeMap, initiativeId, initiative));
    return initiative;
  };

  deleteInitiative = async (workspaceSlug: string, initiativeId: string) => {
    await this.initiativeService.destroy(workspaceSlug, initiativeId);
    runInAction(() => unset(this.initiativeMap, initiativeId));
  };

  fetchLabels = async (workspaceSlug: string) => {
    const labels = await this.initiativeService.listLabels(workspaceSlug);
    runInAction(() => {
      this.labelMap = Object.fromEntries(labels.map((label) => [label.id, label]));
    });
    return labels;
  };
}
