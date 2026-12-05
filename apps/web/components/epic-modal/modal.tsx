/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React from "react";
import { useParams } from "next/navigation";
import { mutate } from "swr";
import { useTranslation } from "@plane/i18n";
import type { TIssue } from "@plane/types";
// components
import { CreateUpdateIssueModal } from "@/components/issues/issue-modal/modal";
import { getEpicsProgressKey } from "@/components/majelan/epics/keys";

export interface EpicModalProps {
  data?: Partial<TIssue>;
  isOpen: boolean;
  onClose: () => void;
  beforeFormSubmit?: () => Promise<void>;
  onSubmit?: (res: TIssue) => Promise<void>;
  fetchIssueDetails?: boolean;
  primaryButtonText?: {
    default: string;
    loading: string;
  };
  isProjectSelectionDisabled?: boolean;
}

export function CreateUpdateEpicModal(props: EpicModalProps) {
  const { workspaceSlug } = useParams();
  const { t } = useTranslation();

  return (
    <CreateUpdateIssueModal
      {...props}
      isEpic
      // Drafts are work items: closing an epic form must not save one.
      withDraftIssueWrapper={false}
      modalTitle={props.data?.id ? t("epic.edit") : t("epic.new")}
      onSubmit={async (res) => {
        if (workspaceSlug && res.project_id)
          await mutate(getEpicsProgressKey(workspaceSlug.toString(), res.project_id));
        await props.onSubmit?.(res);
      }}
    />
  );
}
