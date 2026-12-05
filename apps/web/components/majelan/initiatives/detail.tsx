/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import { debounce } from "lodash-es";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { CalendarOutline } from "@makeplane/propel/icons";
import { Tab, Tabs, TabsList, TabsPanel } from "@makeplane/propel/components/tabs";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { DateRangeSelect } from "@plane/blocks/property-select";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { TInitiative } from "@plane/types";
import { getDate, getDescriptionPlaceholderI18n, renderFormattedPayloadDate } from "@plane/utils";
// components
import { MemberSelect } from "@/components/dropdowns/member/member-select";
import { RichTextEditor } from "@/components/editor/rich-text/editor";
import { ProgressBar } from "@/components/majelan/progress-bar";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";
import { useProjectState } from "@/hooks/store/use-project-state";
import { useWorkspace } from "@/hooks/store/use-workspace";
import { useUserPermissions, useUserProfile } from "@/hooks/store/user";
import { useAppRouter } from "@/hooks/use-app-router";
// services
import { InitiativeService } from "@/services/majelan/initiative.service";
import { WorkspaceService } from "@/services/workspace.service";
// local imports
import { InitiativeLabelSelect } from "./label-select";
import { CreateUpdateInitiativeModal } from "./modal";
import { InitiativeProjectsTab } from "./projects-tab";
import { InitiativeStateDropdown } from "./state-dropdown";
import { InitiativeWorkItemsTab } from "./work-items-tab";

const initiativeService = new InitiativeService();
const workspaceService = new WorkspaceService();

type Props = {
  workspaceSlug: string;
  initiativeId: string;
};

const InitiativeDescription = observer(function InitiativeDescription(props: {
  workspaceSlug: string;
  initiative: TInitiative;
  editable: boolean;
}) {
  const { workspaceSlug, initiative, editable } = props;
  const { t } = useTranslation();
  const { updateInitiative, getInitiativeById } = useInitiatives();
  const { getWorkspaceBySlug } = useWorkspace();
  const workspaceId = getWorkspaceBySlug(workspaceSlug)?.id ?? "";

  const save = useMemo(
    () =>
      debounce((descriptionHtml: string) => {
        // The editor also fires onChange on mount, with the stored value.
        if (descriptionHtml === getInitiativeById(initiative.id)?.description_html) return;
        updateInitiative(workspaceSlug, initiative.id, { description_html: descriptionHtml }).catch(() =>
          setToast({ type: "error", title: t("common.error.label"), message: t("initiative.save_failed") })
        );
      }, 1000),
    [workspaceSlug, initiative.id, updateInitiative, getInitiativeById, t]
  );
  // Leaving the page within the debounce window still saves the last keystrokes.
  useEffect(() => () => save.flush(), [save]);

  const common = {
    id: `initiative-description-${initiative.id}`,
    initialValue: initiative.description_html || "<p></p>",
    workspaceSlug,
    workspaceId,
    // No asset type exists for initiatives, so images are off.
    disabledExtensions: ["image" as const],
    dragDropEnabled: false,
    containerClassName: "min-h-[120px] px-0",
  };

  if (!editable) return <RichTextEditor editable={false} {...common} />;
  return (
    <RichTextEditor
      editable
      {...common}
      onChange={(_description: object, descriptionHtml: string) => save(descriptionHtml)}
      placeholder={(isFocused, description) => t(`${getDescriptionPlaceholderI18n(isFocused, description)}`)}
      searchMentionCallback={async (payload) => await workspaceService.searchEntity(workspaceSlug, payload)}
      uploadFile={async () => {
        throw new Error("Images are not supported in initiative descriptions.");
      }}
      duplicateFile={async () => {
        throw new Error("Images are not supported in initiative descriptions.");
      }}
    />
  );
});

export const InitiativeDetail = observer(function InitiativeDetail({ workspaceSlug, initiativeId }: Props) {
  const { t } = useTranslation();
  const router = useAppRouter();
  // store hooks
  const { getInitiativeById, fetchInitiative, fetchLabels, updateInitiative, deleteInitiative } = useInitiatives();
  const { fetchWorkspaceStates } = useProjectState();
  const { allowPermissions } = useUserPermissions();
  const { data: userProfile } = useUserProfile();
  // states
  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  // Remounts the description editor after a modal edit, which can change the description.
  const [editCount, setEditCount] = useState(0);
  // fetch: labels for the pills, workspace states for work items of any project
  const { error } = useSWR(`MAJELAN_INITIATIVE_${workspaceSlug}_${initiativeId}`, () =>
    Promise.all([
      fetchInitiative(workspaceSlug, initiativeId),
      fetchLabels(workspaceSlug),
      fetchWorkspaceStates(workspaceSlug),
    ])
  );
  // derived values
  const initiative = getInitiativeById(initiativeId);
  const canEdit = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.WORKSPACE,
    workspaceSlug
  );

  if (!initiative)
    return error ? (
      <div className="grid h-full w-full place-items-center text-body-sm-regular text-tertiary">
        {t("initiative.not_found")}
      </div>
    ) : null;

  const showError = () =>
    setToast({ type: "error", title: t("common.error.label"), message: t("initiative.save_failed") });
  const update = (data: Partial<TInitiative>) => updateInitiative(workspaceSlug, initiative.id, data).catch(showError);
  const updateLabels = (labelIds: string[]) =>
    initiativeService
      .setLabels(workspaceSlug, initiative.id, labelIds)
      .then(() => fetchInitiative(workspaceSlug, initiative.id))
      .catch(showError);

  const handleDelete = async () => {
    setIsDeleting(true);
    try {
      await deleteInitiative(workspaceSlug, initiative.id);
      setToast({ type: "success", title: t("common.success"), message: t("initiative.deleted") });
      router.push(`/${workspaceSlug}/initiatives/`);
    } catch {
      setToast({ type: "error", title: t("common.error.label"), message: t("initiative.delete_failed") });
      setIsDeleting(false);
      setIsDeleteOpen(false);
    }
  };

  const { progress } = initiative;

  return (
    <div className="flex h-full w-full flex-col gap-5 overflow-y-auto px-page-x py-5">
      <div className="flex items-start justify-between gap-4">
        <h1 className="text-h4-semibold break-words text-primary">{initiative.name}</h1>
        {canEdit && (
          <div className="flex flex-shrink-0 items-center gap-2">
            <Button
              variant="secondary"
              size="md"
              stretch="auto"
              label={t("initiative.edit")}
              onClick={() => setIsEditOpen(true)}
            />
            <Button
              variant="danger"
              size="md"
              stretch="auto"
              label={t("delete")}
              onClick={() => setIsDeleteOpen(true)}
            />
          </div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <InitiativeStateDropdown value={initiative.state} onChange={(state) => update({ state })} disabled={!canEdit} />
        <MemberSelect
          value={initiative.lead}
          onChange={(id) => update({ lead: id || null })}
          multiple={false}
          clearable
          placeholder={t("lead")}
          variant="pill-sm"
          disabled={!canEdit}
        />
        <DateRangeSelect
          variant="pill-sm"
          className="max-w-none"
          value={{ from: getDate(initiative.start_date) ?? null, to: getDate(initiative.end_date) ?? null }}
          onChange={(range) =>
            update({
              start_date: range.from ? renderFormattedPayloadDate(range.from) : null,
              end_date: range.to ? renderFormattedPayloadDate(range.to) : null,
            })
          }
          placeholder={`${t("start_date")} - ${t("end_date")}`}
          icon={<CalendarOutline />}
          weekStartsOn={userProfile?.start_of_the_week}
          disabled={!canEdit}
        />
        <InitiativeLabelSelect
          workspaceSlug={workspaceSlug}
          value={initiative.label_ids}
          onChange={updateLabels}
          canCreate={canEdit}
          disabled={!canEdit}
        />
      </div>
      <div className="flex items-center gap-3">
        <ProgressBar progress={progress} />
        <span className="text-caption-md-regular text-tertiary">
          {t("initiative.progress", {
            done: progress.completed,
            in_progress: progress.started,
            todo: progress.backlog + progress.unstarted,
          })}
        </span>
      </div>
      <InitiativeDescription
        key={`${initiative.id}-${editCount}`}
        workspaceSlug={workspaceSlug}
        initiative={initiative}
        editable={canEdit}
      />
      <Tabs variant="underline" defaultValue="work-items">
        <TabsList>
          <Tab value="work-items" label={t("initiative.tabs.work_items")} />
          <Tab value="projects" label={t("initiative.tabs.projects")} />
        </TabsList>
        <TabsPanel value="work-items">
          <InitiativeWorkItemsTab workspaceSlug={workspaceSlug} initiativeId={initiative.id} canEdit={canEdit} />
        </TabsPanel>
        <TabsPanel value="projects">
          <InitiativeProjectsTab workspaceSlug={workspaceSlug} initiative={initiative} canEdit={canEdit} />
        </TabsPanel>
      </Tabs>
      {canEdit && (
        <>
          <CreateUpdateInitiativeModal
            isOpen={isEditOpen}
            onClose={() => {
              setIsEditOpen(false);
              setEditCount((count) => count + 1);
            }}
            workspaceSlug={workspaceSlug}
            data={initiative}
          />
          <ConfirmDialog
            isOpen={isDeleteOpen}
            handleClose={() => setIsDeleteOpen(false)}
            handleSubmit={handleDelete}
            isSubmitting={isDeleting}
            title={t("initiative.delete")}
            content={t("initiative.delete_confirm", { name: initiative.name })}
          />
        </>
      )}
    </div>
  );
});
