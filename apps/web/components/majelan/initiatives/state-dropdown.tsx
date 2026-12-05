/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import {
  InitiativeCancelled,
  InitiativeCompleted,
  InitiativeDraft,
  InitiativeInProgress,
  InitiativePlanned,
} from "@makeplane/propel/icons";
import { Select } from "@plane/blocks/select";
import { useTranslation } from "@plane/i18n";
import type { TInitiativeState } from "@plane/types";
import { cn } from "@plane/utils";

export const INITIATIVE_STATES: TInitiativeState[] = ["DRAFT", "PLANNED", "ACTIVE", "COMPLETED", "CLOSED"];

const STATE_ICONS = {
  DRAFT: InitiativeDraft,
  PLANNED: InitiativePlanned,
  ACTIVE: InitiativeInProgress,
  COMPLETED: InitiativeCompleted,
  CLOSED: InitiativeCancelled,
} satisfies Record<TInitiativeState, unknown>;

export function InitiativeStateIcon({ state, className }: { state: TInitiativeState; className?: string }) {
  const StateIcon = STATE_ICONS[state];
  return <StateIcon className={cn("size-4 flex-shrink-0", className)} />;
}

type Props = {
  value: TInitiativeState;
  onChange: (state: TInitiativeState) => void;
  tabIndex?: number;
  disabled?: boolean;
};

export function InitiativeStateDropdown({ value, onChange, tabIndex, disabled }: Props) {
  const { t } = useTranslation();
  return (
    <Select<TInitiativeState>
      getValues={() => INITIATIVE_STATES}
      value={value}
      onChange={(state) => onChange(state as TInitiativeState)}
      getOptionValue={(state) => state}
      getOptionLabel={(state) => t(`initiative.state.${state}`)}
      getOptionIcon={(state) => <InitiativeStateIcon state={state} />}
      showSearch={false}
      pinSelected={false}
      disabled={disabled}
    >
      <Select.Trigger
        variant="pill-sm"
        className="min-h-0"
        tabIndex={tabIndex}
        appendIcon={null}
        prependIcon={<InitiativeStateIcon state={value} />}
      >
        {t(`initiative.state.${value}`)}
      </Select.Trigger>
    </Select>
  );
}
