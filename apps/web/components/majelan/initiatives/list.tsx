/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Tooltip } from "@makeplane/propel/components/tooltip";
import { EditOutline } from "@makeplane/propel/icons";
import { LabelPill } from "@plane/blocks/property-select";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { TInitiative } from "@plane/types";
import { renderFormattedDate } from "@plane/utils";
// components
import { ListItem } from "@/components/core/list";
import { ButtonAvatars } from "@/components/dropdowns/member/avatar";
import { ProgressBar } from "@/components/majelan/progress-bar";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";
import { useUserPermissions } from "@/hooks/store/user";
// local imports
import { useInitiativeFilters } from "./list-filters";
import { CreateUpdateInitiativeModal } from "./modal";
import { InitiativeStateIcon } from "./state-dropdown";

type RowProps = {
  workspaceSlug: string;
  initiative: TInitiative;
  onEdit?: (initiative: TInitiative) => void;
};

const InitiativeListRow = observer(function InitiativeListRow({ workspaceSlug, initiative, onEdit }: RowProps) {
  const parentRef = useRef<HTMLDivElement>(null);
  const { t } = useTranslation();
  const { labelMap } = useInitiatives();
  const dates = [initiative.start_date, initiative.end_date].map((date) => renderFormattedDate(date) ?? "…");

  return (
    <div ref={parentRef}>
      <ListItem
        id={`initiative-${initiative.id}`}
        title={initiative.name}
        itemLink={`/${workspaceSlug}/initiatives/${initiative.id}/`}
        quickActionElement={
          <div className="flex items-center gap-3">
            {initiative.label_ids.map((labelId) =>
              labelMap[labelId] ? <LabelPill key={labelId} label={labelMap[labelId]} variant="outline" /> : null
            )}
            {(initiative.start_date || initiative.end_date) && (
              <span className="text-caption-md-regular whitespace-nowrap text-tertiary">{dates.join(" - ")}</span>
            )}
            <Tooltip label={t(`initiative.state.${initiative.state}`)}>
              <Icon size="md" icon={<InitiativeStateIcon state={initiative.state} />} />
            </Tooltip>
            {initiative.lead && <ButtonAvatars showTooltip userIds={initiative.lead} size="xs" />}
            <ProgressBar progress={initiative.progress} />
            {onEdit && (
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={t("initiative.edit")}
                icon={<Icon icon={EditOutline} />}
                onClick={() => onEdit(initiative)}
              />
            )}
          </div>
        }
        parentRef={parentRef}
      />
    </div>
  );
});

export const InitiativeList = observer(function InitiativeList({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  // store hooks
  const { workspaceInitiativeIds, getInitiativeById, fetchInitiatives, fetchLabels } = useInitiatives();
  const { allowPermissions } = useUserPermissions();
  const { states, labelIds } = useInitiativeFilters();
  // states
  const [editedInitiative, setEditedInitiative] = useState<TInitiative | undefined>();
  // fetch
  const { isLoading } = useSWR(`MAJELAN_INITIATIVES_${workspaceSlug}`, () =>
    Promise.all([fetchInitiatives(workspaceSlug), fetchLabels(workspaceSlug)])
  );
  // derived values
  const canEdit = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.WORKSPACE,
    workspaceSlug
  );
  const initiatives = workspaceInitiativeIds
    .map((id) => getInitiativeById(id))
    .filter((initiative): initiative is TInitiative => !!initiative)
    .filter(
      (initiative) =>
        (states.length === 0 || states.includes(initiative.state)) &&
        (labelIds.length === 0 || initiative.label_ids.some((id) => labelIds.includes(id)))
    );

  if (isLoading && workspaceInitiativeIds.length === 0) return null;

  if (initiatives.length === 0)
    return (
      <div className="grid h-full w-full place-items-center text-body-sm-regular text-tertiary">
        {workspaceInitiativeIds.length === 0 ? t("initiative.empty.title") : t("initiative.empty.filtered")}
      </div>
    );

  return (
    <div className="flex h-full w-full flex-col overflow-y-auto">
      {initiatives.map((initiative) => (
        <InitiativeListRow
          key={initiative.id}
          workspaceSlug={workspaceSlug}
          initiative={initiative}
          onEdit={canEdit ? setEditedInitiative : undefined}
        />
      ))}
      <CreateUpdateInitiativeModal
        isOpen={!!editedInitiative}
        onClose={() => setEditedInitiative(undefined)}
        workspaceSlug={workspaceSlug}
        data={editedInitiative}
      />
    </div>
  );
});
