/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR, { mutate as globalMutate } from "swr";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { CloseOutline, InitiativeOutline } from "@makeplane/propel/icons";
import { Select } from "@plane/blocks/select";
import type { SelectPaginationParams } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TInitiative, TPaginatedResponse } from "@plane/types";
// components
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";
// services
import { InitiativeService } from "@/services/majelan/initiative.service";
// local imports
import { InitiativeStateIcon } from "./state-dropdown";

const initiativeService = new InitiativeService();

type Props = {
  workspaceSlug: string;
  issueId: string;
  disabled: boolean;
};

/** The work item sidebar's "Initiatives" row: linked initiatives as chips, plus add/remove for members. */
export const WorkItemInitiatives = observer(function WorkItemInitiatives(props: Props) {
  const { workspaceSlug, issueId, disabled } = props;
  const { t } = useTranslation();
  const { fetchInitiatives } = useInitiatives();
  const { data: initiatives, mutate } = useSWR(`MAJELAN_WORK_ITEM_INITIATIVES_${workspaceSlug}_${issueId}`, () =>
    initiativeService.list(workspaceSlug, { work_item: issueId })
  );

  // Always refetched: the store may hold only the initiatives opened one by one.
  const getValues = useCallback(
    async ({ search }: SelectPaginationParams): Promise<TPaginatedResponse<TInitiative[]>> => {
      const all = await fetchInitiatives(workspaceSlug);
      const query = search?.trim().toLocaleLowerCase();
      const results = all.filter((initiative) => !query || initiative.name.toLocaleLowerCase().includes(query));
      return { results, next_page_results: false };
    },
    [fetchInitiatives, workspaceSlug]
  );

  // Also refreshes the initiative page's work items tab if it is mounted under the peek view.
  const refresh = (initiativeId: string) =>
    Promise.all([mutate(), globalMutate(`MAJELAN_INITIATIVE_WORK_ITEMS_${workspaceSlug}_${initiativeId}`)]);
  const showError = () =>
    setToast({ type: "error", title: t("common.error.label"), message: t("initiative.link_failed") });
  const handleAdd = (initiativeId: string) =>
    initiativeService
      .addWorkItems(workspaceSlug, initiativeId, [issueId])
      .catch(showError)
      .then(() => refresh(initiativeId));
  const handleRemove = (initiativeId: string) =>
    initiativeService
      .removeWorkItems(workspaceSlug, initiativeId, [issueId])
      .catch(showError)
      .then(() => refresh(initiativeId));

  return (
    <SidebarPropertyListItem icon={InitiativeOutline} label={t("initiative.label")}>
      {initiatives?.map((initiative) => (
        <span
          key={initiative.id}
          className="flex max-w-full items-center gap-1 rounded-sm border border-subtle px-1.5 py-0.5 text-caption-md-regular text-secondary"
        >
          <InitiativeStateIcon state={initiative.state} className="size-3.5" />
          <Link href={`/${workspaceSlug}/initiatives/${initiative.id}/`} className="truncate hover:underline">
            {initiative.name}
          </Link>
          {!disabled && (
            <IconButton
              variant="ghost"
              size="sm"
              aria-label={t("initiative.remove")}
              icon={<Icon icon={CloseOutline} />}
              onClick={() => handleRemove(initiative.id)}
            />
          )}
        </span>
      ))}
      {disabled
        ? initiatives?.length === 0 && <span className="text-body-xs-regular text-placeholder">{t("common.none")}</span>
        : initiatives && (
            <Select<TInitiative>
              infinite
              getValues={getValues}
              value={null}
              onChange={(initiativeId) => void handleAdd(initiativeId)}
              getOptionValue={(initiative) => initiative.id}
              getOptionLabel={(initiative) => initiative.name}
              getOptionIcon={(initiative) => <InitiativeStateIcon state={initiative.state} />}
              filterOption={(initiative) => !initiatives.some((linked) => linked.id === initiative.id)}
              placeholder={t("initiative.add_to")}
            >
              <Select.Trigger variant="select-ghost-md" className="min-h-8">
                {t("initiative.add_to")}
              </Select.Trigger>
            </Select>
          )}
    </SidebarPropertyListItem>
  );
});
