/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TProgress } from "@plane/types";

export function ProgressBar({ progress }: { progress: TProgress }) {
  const { completed, total } = progress;
  const percent = total > 0 ? Math.round((completed / total) * 100) : 0;

  return (
    <div className="flex flex-shrink-0 items-center gap-2">
      <div
        className="h-1.5 w-20 overflow-hidden rounded-full bg-layer-3"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={completed}
      >
        <div className="h-full rounded-full bg-success-primary" style={{ width: `${percent}%` }} />
      </div>
      <span className="text-caption-md-regular whitespace-nowrap text-tertiary">
        {completed}/{total}
      </span>
    </div>
  );
}
