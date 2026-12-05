/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
// services
import { FeaturesService } from "@/services/majelan/features.service";

const featuresService = new FeaturesService();

export const useProjectEpics = (
  workspaceSlug: string | undefined,
  projectId: string | undefined
): { isEnabled: boolean | undefined; setEnabled: (value: boolean) => Promise<void> } => {
  const { data, mutate } = useSWR(
    workspaceSlug && projectId ? `PROJECT_FEATURES_${workspaceSlug}_${projectId}` : null,
    workspaceSlug && projectId ? () => featuresService.getProjectFeatures(workspaceSlug, projectId) : null
  );

  // Errors propagate: the PATCH is admin-only and refused while the project still has epics.
  const setEnabled = async (value: boolean) => {
    if (!workspaceSlug || !projectId) return;
    const features = await featuresService.updateProjectFeatures(workspaceSlug, projectId, { epics: value });
    await mutate(features, { revalidate: false });
  };

  return { isEnabled: data?.epics, setEnabled };
};
