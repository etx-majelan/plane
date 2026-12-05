/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// SWR key of a project's epic list, refreshed by the epic modal and the type switcher.
export const getEpicsProgressKey = (workspaceSlug: string, projectId: string) =>
  `PROJECT_EPICS_PROGRESS_${workspaceSlug}_${projectId}`;
