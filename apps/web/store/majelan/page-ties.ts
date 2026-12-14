/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ILinkDetails, TPageFilterProps } from "@plane/types";

const PAGE_URL_ID = /\/pages\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/i;

/** Page ids that a module's links point at: a page is tied to a module through a link to its URL. */
export const pageIdsFromModuleLinks = (links: ILinkDetails[] | undefined): string[] =>
  (links ?? []).flatMap((link) => {
    const match = PAGE_URL_ID.exec(link.url ?? "");
    return match ? [match[1].toLowerCase()] : [];
  });

/**
 * Module and epic filters of the Pages list: a page matches when one of the selected modules links to it
 * and one of the selected epics is cited by it (each group is ignored when empty).
 */
export const matchesPageTies = (
  pageId: string | undefined,
  filters: TPageFilterProps | undefined,
  getModuleLinks: (moduleId: string) => ILinkDetails[] | undefined,
  epicPageIds: Record<string, string[]>
): boolean => {
  const modules = filters?.modules ?? [];
  const epics = filters?.epics ?? [];
  if (modules.length === 0 && epics.length === 0) return true;
  const id = pageId?.toLowerCase();
  if (!id) return false;
  if (modules.length > 0 && !modules.some((moduleId) => pageIdsFromModuleLinks(getModuleLinks(moduleId)).includes(id)))
    return false;
  if (epics.length > 0 && !epics.some((epicId) => (epicPageIds[epicId] ?? []).includes(id))) return false;
  return true;
};
