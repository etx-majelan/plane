/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRouter, useSearchParams } from "next/navigation";
// plane imports
import { StateOutline } from "@makeplane/propel/icons";
import { Select } from "@plane/blocks/select";
import { useTranslation } from "@plane/i18n";
import type { TInitiativeState } from "@plane/types";
// hooks
import { useQueryParams } from "@/hooks/use-query-params";
// local imports
import { InitiativeLabelSelect } from "./label-select";
import { INITIATIVE_STATES, InitiativeStateIcon } from "./state-dropdown";

const STATE_PARAM = "state";
const LABELS_PARAM = "labels";

/** The list filters, kept in the URL query as comma-separated `state` and `labels`. */
export const useInitiativeFilters = () => {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { updateQueryParams } = useQueryParams();

  const read = (key: string) => searchParams.get(key)?.split(",").filter(Boolean) ?? [];
  const write = (key: string, values: string[]) =>
    router.replace(
      values.length > 0
        ? updateQueryParams({ paramsToAdd: { [key]: values.join(",") } })
        : updateQueryParams({ paramsToRemove: [key] })
    );

  return {
    states: read(STATE_PARAM).filter((state): state is TInitiativeState =>
      INITIATIVE_STATES.includes(state as TInitiativeState)
    ),
    labelIds: read(LABELS_PARAM),
    setStates: (states: string[]) => write(STATE_PARAM, states),
    setLabelIds: (labelIds: string[]) => write(LABELS_PARAM, labelIds),
  };
};

export function InitiativeListFilters({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  const { states, labelIds, setStates, setLabelIds } = useInitiativeFilters();

  return (
    <div className="flex items-center gap-2">
      <Select<TInitiativeState>
        multiple
        getValues={() => INITIATIVE_STATES}
        value={states}
        onChange={setStates}
        getOptionValue={(state) => state}
        getOptionLabel={(state) => t(`initiative.state.${state}`)}
        getOptionIcon={(state) => <InitiativeStateIcon state={state} />}
        showSearch={false}
        pinSelected={false}
      >
        <Select.Trigger<TInitiativeState>
          variant="pill-sm"
          className="min-h-0"
          prependIcon={<StateOutline aria-hidden="true" />}
        >
          {(selected) =>
            selected.length > 0
              ? selected.map((state) => t(`initiative.state.${state}`)).join(", ")
              : t("initiative.state.label")
          }
        </Select.Trigger>
      </Select>
      <InitiativeLabelSelect workspaceSlug={workspaceSlug} value={labelIds} onChange={setLabelIds} />
    </div>
  );
}
