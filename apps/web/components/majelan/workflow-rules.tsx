/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import type { FormEvent } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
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
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { InputField } from "@makeplane/propel/components/input-field";
import { DeleteOutline, EditOutline } from "@makeplane/propel/icons";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
// components
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useLabel } from "@/hooks/store/use-label";
import { useMember } from "@/hooks/store/use-member";
import { useProjectState } from "@/hooks/store/use-project-state";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import type { TWorkflowRule, TWorkflowRuleInput, TWorkflowRules } from "@/services/majelan/workflow-rules.service";
import { WorkflowRulesService } from "@/services/majelan/workflow-rules.service";

const service = new WorkflowRulesService();
const T = "project_settings.workflow_rules";

type TOption = { id: string; name: string };
type TOptions = Record<"states" | "labels" | "members" | "types", TOption[]>;

const NEW_RULE: TWorkflowRuleInput = {
  name: "",
  trigger: "state_changed",
  trigger_id: null,
  type_id: null,
  label_id: null,
  state_id: null,
  state_target: "item",
  assignee_id: null,
  add_label_id: null,
};

type PickerProps = {
  id: string;
  label: string;
  options: TOption[];
  value: string | null;
  onChange: (id: string | null) => void;
  /** The choice that stands for null; without it a value is required */
  empty?: string;
};

function Picker({ id, label, options, value, onChange, empty }: PickerProps) {
  const { t } = useTranslation();
  const choices = empty ? [{ id: "", name: empty }, ...options] : options;
  return (
    <div className="flex items-center justify-between gap-4">
      <label htmlFor={id} className="text-body-xs-medium text-secondary">
        {label}
      </label>
      <Select<TOption>
        getValues={() => choices}
        value={choices.find((option) => option.id === (value ?? "")) ?? null}
        onChange={(next) => onChange(next || null)}
        getOptionValue={(option) => option.id}
        getOptionLabel={(option) => option.name}
        pinSelected={false}
        placeholder={t(`${T}.deleted`)}
      >
        <Select.Trigger id={id} variant="select-md" className="max-w-64">
          <Select.Value />
        </Select.Trigger>
      </Select>
    </div>
  );
}

type ModalProps = {
  workspaceSlug: string;
  projectId: string;
  /** The rule to edit, or null to create one */
  rule: TWorkflowRule | null;
  options: TOptions;
  onClose: () => void;
  onSaved: () => void;
};

function WorkflowRuleModal({ workspaceSlug, projectId, rule, options, onClose, onSaved }: ModalProps) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState<TWorkflowRuleInput>(() => {
    if (!rule) return NEW_RULE;
    // A deleted reference stays until it is picked again (the API refuses it): clearing it would mean "any"
    const { id: _id, missing: _missing, ...fields } = rule;
    return fields;
  });
  const [isSubmitting, setIsSubmitting] = useState(false);
  const set = (change: Partial<TWorkflowRuleInput>) => setDraft((current) => ({ ...current, ...change }));
  const onState = draft.trigger === "state_changed";
  const canSave = !!draft.name.trim() && !!(draft.state_id || draft.assignee_id || draft.add_label_id);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting || !canSave) return;
    setIsSubmitting(true);
    try {
      if (rule) await service.update(workspaceSlug, projectId, rule.id, draft);
      else await service.create(workspaceSlug, projectId, draft);
      onSaved();
      onClose();
    } catch (err) {
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: (err as TMajelanServiceError)?.error ?? t("error"),
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  const legend = (key: string) => <legend className="mb-2 text-body-sm-medium text-primary">{t(`${T}.${key}`)}</legend>;

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent size="md">
        <form onSubmit={(e) => void handleSubmit(e)}>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{t(`${T}.${rule ? "edit" : "add"}`)}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogMain>
            <DialogBody>
              <div className="flex flex-col gap-5">
                <InputField
                  size="xl"
                  orientation="vertical"
                  id="mx-rule-name"
                  name="name"
                  type="text"
                  maxLength={100}
                  value={draft.name}
                  onChange={(e) => set({ name: e.target.value })}
                  placeholder={t(`${T}.name_placeholder`)}
                  aria-label={t(`${T}.name`)}
                />
                <fieldset className="flex flex-col gap-2">
                  {legend("when")}
                  <Picker
                    id="mx-rule-trigger"
                    label={t(`${T}.trigger`)}
                    options={[
                      { id: "state_changed", name: t(`${T}.state_changed`) },
                      { id: "label_added", name: t(`${T}.label_added`) },
                    ]}
                    value={draft.trigger}
                    onChange={(id) => set({ trigger: id as TWorkflowRuleInput["trigger"], trigger_id: null })}
                  />
                  <Picker
                    id="mx-rule-trigger-id"
                    label={t(`${T}.${onState ? "trigger_state" : "trigger_label"}`)}
                    options={onState ? options.states : options.labels}
                    value={draft.trigger_id}
                    onChange={(id) => set({ trigger_id: id })}
                    empty={t(`${T}.${onState ? "any_state" : "any_label"}`)}
                  />
                </fieldset>
                <fieldset className="flex flex-col gap-2">
                  {legend("conditions")}
                  <Picker
                    id="mx-rule-type"
                    label={t(`${T}.type`)}
                    options={options.types}
                    value={draft.type_id}
                    onChange={(id) => set({ type_id: id })}
                    empty={t(`${T}.any_type`)}
                  />
                  <Picker
                    id="mx-rule-label"
                    label={t(`${T}.label`)}
                    options={options.labels}
                    value={draft.label_id}
                    onChange={(id) => set({ label_id: id })}
                    empty={t(`${T}.no_label_condition`)}
                  />
                </fieldset>
                <fieldset className="flex flex-col gap-2">
                  {legend("actions")}
                  <Picker
                    id="mx-rule-state"
                    label={t(`${T}.set_state`)}
                    options={options.states}
                    value={draft.state_id}
                    onChange={(id) => set({ state_id: id })}
                    empty={t(`${T}.no_change`)}
                  />
                  {draft.state_id && (
                    <Picker
                      id="mx-rule-target"
                      label={t(`${T}.state_target`)}
                      options={[
                        { id: "item", name: t(`${T}.item`) },
                        { id: "parent", name: t(`${T}.parent`) },
                      ]}
                      value={draft.state_target}
                      onChange={(id) => set({ state_target: id as TWorkflowRuleInput["state_target"] })}
                    />
                  )}
                  {draft.state_id && draft.state_target === "parent" && (
                    <p className="text-body-xs-regular text-tertiary">{t(`${T}.parent_hint`)}</p>
                  )}
                  <Picker
                    id="mx-rule-assignee"
                    label={t(`${T}.assign`)}
                    options={options.members}
                    value={draft.assignee_id}
                    onChange={(id) => set({ assignee_id: id })}
                    empty={t(`${T}.nobody`)}
                  />
                  <Picker
                    id="mx-rule-add-label"
                    label={t(`${T}.add_label`)}
                    options={options.labels}
                    value={draft.add_label_id}
                    onChange={(id) => set({ add_label_id: id })}
                    empty={t(`${T}.no_label`)}
                  />
                </fieldset>
              </div>
            </DialogBody>
          </DialogMain>
          <DialogActions>
            <Button variant="secondary" size="md" stretch="auto" label={t("common.cancel")} onClick={onClose} />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              type="submit"
              label={t(`${T}.save`)}
              loading={isSubmitting}
              disabled={!canSave}
            />
          </DialogActions>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** The project's workflow rules, in the order they run (project admins). */
export const ProjectWorkflowRules = observer(function ProjectWorkflowRules({
  workspaceSlug,
  projectId,
}: {
  workspaceSlug: string;
  projectId: string;
}) {
  const { t } = useTranslation();
  const { getProjectStates } = useProjectState();
  const { getProjectLabels } = useLabel();
  const {
    getUserDetails,
    project: { getProjectMemberIds },
  } = useMember();
  const { data, error, mutate } = useSWR<TWorkflowRules, TMajelanServiceError>(
    `MAJELAN_WORKFLOW_RULES_${projectId}`,
    () => service.list(workspaceSlug, projectId)
  );
  // null: closed, "new": a new rule
  const [editing, setEditing] = useState<TWorkflowRule | "new" | null>(null);
  const [deleting, setDeleting] = useState<TWorkflowRule | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const options: TOptions = {
    states: getProjectStates(projectId) ?? [],
    labels: getProjectLabels(projectId) ?? [],
    members: (getProjectMemberIds(projectId, false) ?? []).map((id) => ({
      id,
      name: getUserDetails(id)?.display_name ?? "",
    })),
    types: [{ id: "none", name: t(`${T}.no_type`) }, ...(data?.types ?? [])],
  };

  const summary = (rule: TWorkflowRule) => {
    const name = (list: TOption[], id: string | null) =>
      list.find((option) => option.id === id)?.name ?? t(`${T}.deleted`);
    const part = (key: string, list: TOption[], id: string | null) =>
      id ? [t(`${T}.summary.${key}`, { name: name(list, id) })] : [];
    const onState = rule.trigger === "state_changed";
    const when = rule.trigger_id
      ? part(onState ? "state" : "label", onState ? options.states : options.labels, rule.trigger_id)
      : [t(`${T}.summary.${onState ? "any_state" : "any_label"}`)];
    const conditions = [
      ...part("type", options.types, rule.type_id),
      ...part("has_label", options.labels, rule.label_id),
    ];
    const actions = [
      ...part(rule.state_target === "parent" ? "set_parent" : "set_item", options.states, rule.state_id),
      ...part("assign", options.members, rule.assignee_id),
      ...part("add_label", options.labels, rule.add_label_id),
    ];
    return `${[...when, ...conditions].join(", ")} → ${actions.join(", ")}`;
  };

  const handleDelete = async () => {
    if (!deleting) return;
    setIsDeleting(true);
    try {
      await service.remove(workspaceSlug, projectId, deleting.id);
      setDeleting(null);
      void mutate();
    } catch (err) {
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: (err as TMajelanServiceError)?.error ?? t("error"),
      });
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="mt-10 flex flex-col gap-3">
      <SettingsHeading
        variant="h5"
        title={t(`${T}.title`)}
        description={t(`${T}.description`)}
        control={
          data && (
            <Button
              variant="secondary"
              size="md"
              stretch="auto"
              label={t(`${T}.add`)}
              onClick={() => setEditing("new")}
            />
          )
        }
      />
      {error && <p className="text-body-sm-regular text-secondary">{t(`${T}.load_failed`)}</p>}
      {data?.rules.length === 0 && <p className="text-body-sm-regular text-tertiary">{t(`${T}.empty`)}</p>}
      <ul className="flex flex-col divide-y divide-subtle">
        {data?.rules.map((rule) => (
          <li key={rule.id} className="flex items-center justify-between gap-4 py-3">
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-body-sm-medium break-words text-primary">{rule.name}</span>
              <span className="text-body-xs-regular break-words text-tertiary">{summary(rule)}</span>
              {rule.missing.length > 0 && (
                <span className="text-body-xs-regular text-danger-primary">{t(`${T}.broken`)}</span>
              )}
            </div>
            <div className="flex shrink-0 items-center gap-1">
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={`${t(`${T}.edit`)}: ${rule.name}`}
                icon={<Icon icon={EditOutline} />}
                onClick={() => setEditing(rule)}
              />
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={`${t(`${T}.delete`)}: ${rule.name}`}
                icon={<Icon icon={DeleteOutline} />}
                onClick={() => setDeleting(rule)}
              />
            </div>
          </li>
        ))}
      </ul>
      {editing && (
        <WorkflowRuleModal
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          rule={editing === "new" ? null : editing}
          options={options}
          onClose={() => setEditing(null)}
          onSaved={() => void mutate()}
        />
      )}
      <ConfirmDialog
        isOpen={!!deleting}
        handleClose={() => setDeleting(null)}
        handleSubmit={handleDelete}
        isSubmitting={isDeleting}
        title={t(`${T}.delete`)}
        content={t(`${T}.delete_confirm`, { name: deleting?.name ?? "" })}
      />
    </div>
  );
});
