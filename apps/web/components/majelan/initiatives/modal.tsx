/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { Controller, useForm } from "react-hook-form";
// plane imports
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
import { InputField } from "@makeplane/propel/components/input-field";
import { CalendarOutline } from "@makeplane/propel/icons";
import { DateRangeSelect } from "@plane/blocks/property-select";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { TInitiative, TInitiativeState } from "@plane/types";
import { getDate, getDescriptionPlaceholderI18n, renderFormattedPayloadDate } from "@plane/utils";
// components
import { MemberSelect } from "@/components/dropdowns/member/member-select";
import { RichTextEditor } from "@/components/editor/rich-text/editor";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";
import { useWorkspace } from "@/hooks/store/use-workspace";
import { useUserPermissions, useUserProfile } from "@/hooks/store/user";
// services
import { InitiativeService } from "@/services/majelan/initiative.service";
import { WorkspaceService } from "@/services/workspace.service";
// local imports
import { InitiativeLabelSelect } from "./label-select";
import { InitiativeStateDropdown } from "./state-dropdown";

const initiativeService = new InitiativeService();
const workspaceService = new WorkspaceService();

type TFormValues = {
  name: string;
  description_html: string;
  state: TInitiativeState;
  lead: string | null;
  start_date: string | null;
  end_date: string | null;
  label_ids: string[];
};

type Props = {
  isOpen: boolean;
  onClose: () => void;
  workspaceSlug: string;
  /** The initiative to edit; omitted to create one. */
  data?: TInitiative;
};

// DRF answers a 400 with `{ field: ["message"] }`; other errors carry `error` or `detail`.
const getApiMessage = (err: unknown): string | undefined => {
  if (!err || typeof err !== "object") return undefined;
  const first = Object.values(err as Record<string, unknown>).flat()[0];
  return typeof first === "string" ? first : undefined;
};

const sameIds = (a: string[], b: string[]) => a.length === b.length && a.every((id) => b.includes(id));

const InitiativeForm = observer(function InitiativeForm(props: Omit<Props, "isOpen">) {
  const { onClose, workspaceSlug, data } = props;
  const { t } = useTranslation();
  // store hooks
  const { createInitiative, updateInitiative, fetchInitiative } = useInitiatives();
  const { getWorkspaceBySlug } = useWorkspace();
  const { allowPermissions } = useUserPermissions();
  const { data: userProfile } = useUserProfile();
  // derived values
  const workspaceId = getWorkspaceBySlug(workspaceSlug)?.id ?? "";
  const canCreateLabel = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.WORKSPACE,
    workspaceSlug
  );
  // form
  const {
    control,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<TFormValues>({
    defaultValues: {
      name: data?.name ?? "",
      description_html: data?.description_html || "<p></p>",
      state: data?.state ?? "DRAFT",
      lead: data?.lead ?? null,
      start_date: data?.start_date ?? null,
      end_date: data?.end_date ?? null,
      label_ids: data?.label_ids ?? [],
    },
  });

  const onSubmit = async ({ label_ids, ...payload }: TFormValues) => {
    let saved: TInitiative | undefined;
    try {
      const initiative = data
        ? await updateInitiative(workspaceSlug, data.id, payload)
        : await createInitiative(workspaceSlug, payload);
      saved = initiative;
      // Labels are links, not a field of the initiative payload.
      if (!sameIds(label_ids, initiative.label_ids)) {
        await initiativeService.setLabels(workspaceSlug, initiative.id, label_ids);
        await fetchInitiative(workspaceSlug, initiative.id);
      }
      setToast({
        type: "success",
        title: t("common.success"),
        message: t(data ? "initiative.updated" : "initiative.created"),
      });
      onClose();
    } catch (err) {
      // Once created, a retry would create a second initiative: close instead.
      const created = !data && !!saved;
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: created ? t("initiative.labels_failed") : (getApiMessage(err) ?? t("initiative.save_failed")),
      });
      if (created) onClose();
    }
  };

  return (
    <form className="flex min-h-0 flex-1 flex-col" onSubmit={handleSubmit(onSubmit)}>
      <DialogMain>
        <DialogHeader>
          <DialogHeading>
            <DialogTitle>{t(data ? "initiative.edit" : "initiative.new")}</DialogTitle>
          </DialogHeading>
        </DialogHeader>
        <DialogBody tabIndex={0}>
          <div className="space-y-3">
            <Controller
              control={control}
              name="name"
              rules={{
                required: t("title_is_required"),
                maxLength: { value: 255, message: t("title_should_be_less_than_255_characters") },
              }}
              render={({ field: { value, onChange } }) => (
                <InputField
                  size="xl"
                  orientation="vertical"
                  error={errors.name?.message}
                  id="name"
                  name="name"
                  type="text"
                  value={value}
                  onChange={onChange}
                  placeholder={t("initiative.name")}
                  aria-label={t("initiative.name")}
                />
              )}
            />
            <Controller
              control={control}
              name="description_html"
              render={({ field: { value, onChange } }) => (
                <RichTextEditor
                  editable
                  id="initiative-modal-editor"
                  initialValue={value}
                  workspaceSlug={workspaceSlug}
                  workspaceId={workspaceId}
                  // No asset type exists for initiatives, so images are off.
                  disabledExtensions={["image"]}
                  dragDropEnabled={false}
                  onChange={(_description: object, descriptionHtml: string) => onChange(descriptionHtml)}
                  placeholder={(isFocused, description) =>
                    t(`${getDescriptionPlaceholderI18n(isFocused, description)}`)
                  }
                  searchMentionCallback={async (payload) => await workspaceService.searchEntity(workspaceSlug, payload)}
                  containerClassName="min-h-[120px] rounded-md border border-subtle"
                  uploadFile={async () => {
                    throw new Error("Images are not supported in initiative descriptions.");
                  }}
                  duplicateFile={async () => {
                    throw new Error("Images are not supported in initiative descriptions.");
                  }}
                />
              )}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Controller
                control={control}
                name="state"
                render={({ field: { value, onChange } }) => (
                  <InitiativeStateDropdown value={value} onChange={onChange} />
                )}
              />
              <Controller
                control={control}
                name="lead"
                render={({ field: { value, onChange } }) => (
                  <MemberSelect
                    value={value}
                    onChange={(id) => onChange(id || null)}
                    multiple={false}
                    clearable
                    placeholder={t("lead")}
                    variant="pill-sm"
                  />
                )}
              />
              <Controller
                control={control}
                name="start_date"
                render={({ field: { value: startDate, onChange: onChangeStartDate } }) => (
                  <Controller
                    control={control}
                    name="end_date"
                    rules={{
                      validate: (endDate, values) =>
                        !endDate ||
                        !values.start_date ||
                        endDate >= values.start_date ||
                        t("initiative.end_before_start"),
                    }}
                    render={({ field: { value: endDate, onChange: onChangeEndDate } }) => (
                      <DateRangeSelect
                        variant="pill-sm"
                        className="max-w-none"
                        value={{ from: getDate(startDate) ?? null, to: getDate(endDate) ?? null }}
                        onChange={(range) => {
                          onChangeStartDate(range.from ? renderFormattedPayloadDate(range.from) : null);
                          onChangeEndDate(range.to ? renderFormattedPayloadDate(range.to) : null);
                        }}
                        placeholder={`${t("start_date")} - ${t("end_date")}`}
                        icon={<CalendarOutline />}
                        weekStartsOn={userProfile?.start_of_the_week}
                      />
                    )}
                  />
                )}
              />
              <Controller
                control={control}
                name="label_ids"
                render={({ field: { value, onChange } }) => (
                  <InitiativeLabelSelect
                    workspaceSlug={workspaceSlug}
                    value={value}
                    onChange={onChange}
                    canCreate={canCreateLabel}
                  />
                )}
              />
            </div>
            {errors.end_date?.message && (
              <p className="text-caption-md-regular text-danger-primary">{errors.end_date.message}</p>
            )}
          </div>
        </DialogBody>
      </DialogMain>
      <DialogActions>
        <Button variant="secondary" size="md" stretch="auto" onClick={onClose} label={t("cancel")} />
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          type="submit"
          loading={isSubmitting}
          label={isSubmitting ? t(data ? "updating" : "creating") : t(data ? "initiative.update" : "initiative.create")}
        />
      </DialogActions>
    </form>
  );
});

export function CreateUpdateInitiativeModal(props: Props) {
  const { isOpen, onClose, workspaceSlug, data } = props;
  const { t } = useTranslation();

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      disablePointerDismissal
    >
      <DialogContent size="md" aria-label={t(data ? "initiative.edit" : "initiative.new")}>
        {/* Mounted per open and keyed by initiative: the editor reads its initial value once. */}
        {isOpen && (
          <InitiativeForm key={data?.id ?? "new"} onClose={onClose} workspaceSlug={workspaceSlug} data={data} />
        )}
      </DialogContent>
    </Dialog>
  );
}
