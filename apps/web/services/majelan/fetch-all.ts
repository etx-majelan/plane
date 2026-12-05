/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TPaginationInfo } from "@plane/types";
// services
import type { APIService } from "@/services/api.service";

// Follows the cursor: next_cursor is never empty, next_page_results says whether a page follows.
export async function fetchAll<T>(service: APIService, url: string, params: Record<string, string> = {}): Promise<T[]> {
  const results: T[] = [];
  let cursor = "1000:0:0";
  for (;;) {
    // oxlint-disable-next-line no-await-in-loop -- each page needs the previous page's cursor
    const data: TPaginationInfo & { results: T[] } = await service
      .get(url, { params: { ...params, per_page: 1000, cursor } })
      .then((res) => res?.data)
      .catch((err) => {
        throw err?.response?.data;
      });
    results.push(...data.results);
    if (!data.next_page_results) return results;
    cursor = data.next_cursor;
  }
}
