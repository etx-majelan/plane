/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { unset } from "lodash-es";
import { observer } from "mobx-react";
import { runInAction } from "mobx";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { Loader } from "@plane/blocks/skeleton";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { IIssueLabel } from "@plane/types";
// components
import type { TLabelOperationsCallbacks } from "@/components/labels";
import { CreateUpdateLabelInline, ProjectSettingLabelItem } from "@/components/labels";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useLabel } from "@/hooks/store/use-label";
import { useUserPermissions } from "@/hooks/store/user";
import { useWorkspace } from "@/hooks/store/use-workspace";
// services
import { WorkspaceLabelsService } from "@/services/majelan/workspace-labels.service";

const service = new WorkspaceLabelsService();

export const WorkspaceLabels = observer(function WorkspaceLabels({ workspaceSlug }: { workspaceSlug: string }) {
  const { t } = useTranslation();
  const labelStore = useLabel();
  const { currentWorkspace } = useWorkspace();
  const { allowPermissions } = useUserPermissions();
  const [showForm, setShowForm] = useState(false);
  const [, setIsUpdating] = useState(false);
  const [toDelete, setToDelete] = useState<IIssueLabel | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const isEditable = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);
  useSWR(`WORKSPACE_LABELS_${workspaceSlug}`, () => labelStore.fetchWorkspaceLabels(workspaceSlug));
  const labels = labelStore
    .getWorkspaceLabels(workspaceSlug)
    ?.filter((label) => !label.project_id && label.workspace_id === currentWorkspace?.id);

  // The upstream list is the source of truth: refetch it after each write
  const refresh = <T,>(result: T) => labelStore.fetchWorkspaceLabels(workspaceSlug).then(() => result);
  const callbacks: TLabelOperationsCallbacks = {
    createLabel: (data) => service.create(workspaceSlug, { name: data.name, color: data.color }).then(refresh),
    updateLabel: (labelId, data) =>
      service.update(workspaceSlug, labelId, { name: data.name, color: data.color }).then(refresh),
  };

  const handleDelete = async () => {
    if (!toDelete) return;
    setIsDeleting(true);
    try {
      await service.remove(workspaceSlug, toDelete.id);
      runInAction(() => unset(labelStore.labelMap, [toDelete.id]));
      setToDelete(null);
    } catch {
      setToast({ type: "error", title: t("error"), message: t("workspace_settings.labels.delete_failed") });
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <>
      <ConfirmDialog
        isOpen={!!toDelete}
        handleClose={() => setToDelete(null)}
        handleSubmit={handleDelete}
        isSubmitting={isDeleting}
        title={t("workspace_settings.labels.delete_title")}
        content={t("workspace_settings.labels.delete_content", { name: toDelete?.name ?? "" })}
      />
      <SettingsHeading title={t("common.labels")} description={t("workspace_settings.labels.description")} />
      {isEditable && (
        <div className="flex justify-end pt-6 pb-4">
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            onClick={() => setShowForm(true)}
            label={t("common.add_label")}
          />
        </div>
      )}
      {!labels ? (
        <Loader className="space-y-5">
          <Loader.Item height="42px" />
          <Loader.Item height="42px" />
        </Loader>
      ) : (
        <section className="flex flex-col gap-3 rounded-md border border-subtle-1 bg-layer-1 p-3">
          {showForm && (
            <div className="w-full rounded-md border border-subtle-1 bg-layer-2 px-3 py-2.5">
              <CreateUpdateLabelInline
                labelForm={showForm}
                setLabelForm={setShowForm}
                isUpdating={false}
                labelOperationsCallbacks={callbacks}
                onClose={() => setShowForm(false)}
              />
            </div>
          )}
          {labels.length === 0 && !showForm && (
            <p className="py-6 text-center text-body-sm-regular text-tertiary">
              {t("workspace_settings.labels.empty")}
            </p>
          )}
          {labels.map((label, index) => (
            <ProjectSettingLabelItem
              key={label.id}
              label={label}
              setIsUpdating={setIsUpdating}
              handleLabelDelete={setToDelete}
              isChild={false}
              isLastChild={index === labels.length - 1}
              // Workspace labels have no groups or order to drag into
              onDrop={() => {}}
              isEditable={isEditable}
              labelOperationsCallbacks={callbacks}
            />
          ))}
        </section>
      )}
    </>
  );
});
