/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback } from "react";
import { observer } from "mobx-react";
// plane imports
import { getRandomLabelColor } from "@plane/constants";
import { LabelSelect } from "@plane/blocks/property-select";
import type { LabelOption } from "@plane/blocks/property-select";
import type { SelectPaginationParams, SelectVariant } from "@plane/blocks/select";
import { useTranslation } from "@plane/i18n";
import type { TInitiativeLabel, TPaginatedResponse } from "@plane/types";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";
// services
import { InitiativeService } from "@/services/majelan/initiative.service";

const initiativeService = new InitiativeService();

const toOption = (label: TInitiativeLabel): LabelOption => ({ id: label.id, name: label.name, color: label.color });

type Props = {
  workspaceSlug: string;
  value: string[];
  onChange: (labelIds: string[]) => void;
  /** Offers "Add <query> to labels" on an unmatched search. */
  canCreate?: boolean;
  placeholder?: string;
  variant?: SelectVariant;
  tabIndex?: number;
  disabled?: boolean;
};

export const InitiativeLabelSelect = observer(function InitiativeLabelSelect(props: Props) {
  const {
    workspaceSlug,
    value,
    onChange,
    canCreate = false,
    placeholder,
    variant = "pill-sm",
    tabIndex,
    disabled,
  } = props;
  const { t } = useTranslation();
  const { labelMap, fetchLabels } = useInitiatives();

  const getValues = useCallback(
    async ({ search }: SelectPaginationParams): Promise<TPaginatedResponse<LabelOption[]>> => {
      const labels = Object.keys(labelMap).length > 0 ? Object.values(labelMap) : await fetchLabels(workspaceSlug);
      const query = search?.trim().toLocaleLowerCase();
      const results = labels.filter((label) => !query || label.name.toLocaleLowerCase().includes(query)).map(toOption);
      return { results, next_page_results: false };
    },
    [labelMap, fetchLabels, workspaceSlug]
  );

  const handleCreate = useCallback(
    async (name: string): Promise<LabelOption> => {
      const label = await initiativeService.createLabel(workspaceSlug, { name, color: getRandomLabelColor() });
      await fetchLabels(workspaceSlug);
      return toOption(label);
    },
    [workspaceSlug, fetchLabels]
  );

  // Id-first, so a label that is not loaded yet never drops out of `onChange`.
  const selected = value.map((id) => (labelMap[id] ? toOption(labelMap[id]) : { id, name: id, color: "" }));

  return (
    <LabelSelect
      getValues={getValues}
      value={selected}
      onChange={onChange}
      variant={variant}
      placeholder={placeholder ?? t("initiative.labels")}
      searchPlaceholder={t("initiative.search_labels")}
      createLabel={{ canCreate, onCreate: handleCreate }}
      tabIndex={tabIndex}
      disabled={disabled}
    />
  );
});
