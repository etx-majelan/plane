/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { CloseOutline } from "@makeplane/propel/icons";
// components
import { StateSelect } from "@/components/dropdowns/state/state-select";
// hooks
import { useProjectState } from "@/hooks/store/use-project-state";

type Props<K extends string> = {
  projectId: string;
  keys: readonly K[];
  /** key -> state id, or null for no change */
  mapping: Record<K, string | null>;
  /** Gets the whole mapping, so a PATCH that replaces it keeps the other rows. */
  onChange: (mapping: Record<K, string | null>) => void;
  label: (key: K) => string;
  hint: (key: K) => string;
  noChangeLabel: string;
};

/** One row per key with a state picker that can be cleared (no change); shared by the fork's settings pages. */
export const StateMappingList = observer(function StateMappingList<K extends string>(props: Props<K>) {
  const { projectId, keys, mapping: stored, onChange, label, hint, noChangeLabel } = props;
  const { getProjectStateIds } = useProjectState();
  // A deleted state stays in the stored mapping and the PATCH refuses it: show and send it as no change.
  const stateIds = getProjectStateIds(projectId);
  const mapping = Object.fromEntries(
    keys.map((key) => {
      const stateId = stored[key];
      return [key, stateId && stateIds && !stateIds.includes(stateId) ? null : stateId];
    })
  ) as Record<K, string | null>;
  const setState = (key: K, stateId: string | null) => onChange({ ...mapping, [key]: stateId });

  return (
    <ul className="flex flex-col divide-y divide-subtle">
      {keys.map((key) => (
        <li key={key} className="flex items-center justify-between gap-4 py-3">
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="text-body-sm-medium text-primary">{label(key)}</span>
            <span className="text-body-xs-regular text-tertiary">{hint(key)}</span>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <StateSelect
              projectId={projectId}
              value={mapping[key]}
              onChange={(stateId) => setState(key, stateId)}
              variant="select-md"
              placeholder={noChangeLabel}
            />
            {mapping[key] && (
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={noChangeLabel}
                icon={<Icon icon={CloseOutline} />}
                onClick={() => setState(key, null)}
              />
            )}
          </div>
        </li>
      ))}
    </ul>
  );
});
