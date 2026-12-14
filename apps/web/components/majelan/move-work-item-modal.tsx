/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TIssue } from "@plane/types";
// components
import { ProjectSelect } from "@/components/dropdowns/project/project-select";
// hooks
import { useProject } from "@/hooks/store/use-project";
import { useUser } from "@/hooks/store/user";
import { useAppRouter } from "@/hooks/use-app-router";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { WorkItemMoveService } from "@/services/majelan/work-item-move.service";

const service = new WorkItemMoveService();

type Props = { workspaceSlug: string; issue: TIssue; isOpen: boolean; onClose: () => void };

// Moves a work item to another project the user can write in, then opens it under its new key (INFRA-133).
export const MoveWorkItemModal = observer(function MoveWorkItemModal(props: Props) {
  const { workspaceSlug, issue, isOpen, onClose } = props;
  const { t } = useTranslation();
  const router = useAppRouter();
  const { getProjectIdentifierById } = useProject();
  const { projectsWithCreatePermissions } = useUser();
  const [target, setTarget] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const key = `${getProjectIdentifierById(issue.project_id) ?? ""}-${issue.sequence_id}`;

  const submit = async () => {
    if (!target || !issue.project_id) return;
    setSubmitting(true);
    try {
      const result = await service.move(workspaceSlug, issue.project_id, issue.id, target);
      setToast({ type: "success", title: t("work_item_move.moved", { key: result.key }) });
      onClose();
      router.push(`/${workspaceSlug}/browse/${result.key}/`);
    } catch (err) {
      const body = err as TMajelanServiceError & Record<string, string[] | undefined>;
      const message = body?.error ?? body?.project_id?.[0] ?? body?.label_ids?.[0] ?? t("work_item_move.failed");
      setToast({ type: "error", title: t("error"), message });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent size="sm">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{t("work_item_move.title", { key })}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody>
            <div className="flex flex-col gap-3">
              <p className="text-body-xs-regular text-secondary">{t("work_item_move.description")}</p>
              <ProjectSelect
                value={target}
                onChange={setTarget}
                variant="select-md"
                excludeProjectId={issue.project_id ?? undefined}
                filterOption={(projectId) => !!projectsWithCreatePermissions?.[projectId]}
                placeholder={t("work_item_move.placeholder")}
                className="w-full"
              />
            </div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="secondary" size="sm" stretch="auto" onClick={onClose} label={t("cancel")} />
          <Button
            variant="primary"
            size="sm"
            stretch="auto"
            onClick={() => void submit()}
            disabled={!target || submitting}
            loading={submitting}
            label={t("work_item_move.submit")}
          />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
});
