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
import { Checkbox } from "@makeplane/propel/components/checkbox";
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
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TSlackChannel, TSlackNotificationEvents, TSlackProject, TSlackProjectNotification } from "@plane/types";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { SlackService, slackAvailableChannelsKey } from "@/services/majelan/slack.service";

const slackService = new SlackService();
const SWR_OPTIONS = { shouldRetryOnError: false, revalidateOnFocus: false };

export const SLACK_NOTIFICATION_EVENTS: (keyof TSlackNotificationEvents)[] = [
  "on_created",
  "on_state_change",
  "on_comment",
  "on_done_or_cancelled",
];
const ALL_EVENTS: TSlackNotificationEvents = {
  on_created: true,
  on_state_change: true,
  on_comment: true,
  on_done_or_cancelled: true,
};

type Props = {
  workspaceSlug: string;
  /** The mapping to edit (events only), or null to create one. */
  notification: TSlackProjectNotification | null;
  availableProjects: TSlackProject[];
  onClose: () => void;
  onSaved: () => void;
};

/** Configure Slack Channel: pick a project and a channel (create), then the events that post to it. */
export const ProjectNotificationModal = observer(function ProjectNotificationModal(props: Props) {
  const { workspaceSlug, notification, availableProjects, onClose, onSaved } = props;
  const { t } = useTranslation();
  const [projectId, setProjectId] = useState<string | null>(null);
  const [channelId, setChannelId] = useState<string | null>(null);
  const [events, setEvents] = useState<TSlackNotificationEvents>(() =>
    notification
      ? {
          on_created: notification.on_created,
          on_state_change: notification.on_state_change,
          on_comment: notification.on_comment,
          on_done_or_cancelled: notification.on_done_or_cancelled,
        }
      : ALL_EVENTS
  );
  const [isSubmitting, setIsSubmitting] = useState(false);

  // shortcut: lists channels through the project endpoint, which needs a project admin; a workspace-level
  // channel list would lift that once the API has one.
  const { data: channels } = useSWR(
    !notification && projectId ? slackAvailableChannelsKey(projectId) : null,
    () => slackService.getAvailableChannels(workspaceSlug, projectId as string),
    SWR_OPTIONS
  );
  const channel = channels?.find((c) => c.id === channelId);
  const canSave = !!notification || (!!projectId && !!channel);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting || !canSave) return;
    setIsSubmitting(true);
    try {
      if (notification) await slackService.updateProjectNotification(workspaceSlug, notification.id, events);
      else if (projectId && channel)
        await slackService.addProjectNotification(workspaceSlug, {
          project_id: projectId,
          channel_id: channel.id,
          channel_name: channel.name,
          ...events,
        });
      onSaved();
      onClose();
    } catch (err) {
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: (err as TMajelanServiceError)?.error ?? t("workspace_settings.slack.update_failed"),
      });
    } finally {
      setIsSubmitting(false);
    }
  };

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
              <DialogTitle>{t("workspace_settings.slack.notifications.modal.title")}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogMain>
            <DialogBody>
              <div className="flex flex-col gap-4">
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="mx-slack-notification-project" className="text-body-xs-medium text-secondary">
                    {t("workspace_settings.slack.notifications.modal.project")}
                  </label>
                  {notification ? (
                    <span className="text-body-sm-regular">{notification.project.name}</span>
                  ) : (
                    <Select<TSlackProject>
                      value={availableProjects.find((p) => p.id === projectId) ?? null}
                      onChange={(id) => {
                        setProjectId(id);
                        setChannelId(null);
                      }}
                      getValues={() => availableProjects}
                      getOptionValue={(project) => project.id}
                      getOptionLabel={(project) => project.name}
                      placeholder={t("workspace_settings.slack.notifications.modal.project_placeholder")}
                    >
                      <Select.Trigger<TSlackProject> id="mx-slack-notification-project" variant="select-xl">
                        {(selected) => (
                          <span className="grow truncate text-left">
                            {selected[0]?.name ?? (
                              <span className="text-placeholder">
                                {t("workspace_settings.slack.notifications.modal.project_placeholder")}
                              </span>
                            )}
                          </span>
                        )}
                      </Select.Trigger>
                    </Select>
                  )}
                </div>
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="mx-slack-notification-channel" className="text-body-xs-medium text-secondary">
                    {t("workspace_settings.slack.notifications.modal.channel")}
                  </label>
                  {notification ? (
                    <span className="text-body-sm-regular">#{notification.channel_name}</span>
                  ) : (
                    <Select<TSlackChannel>
                      value={channel ?? null}
                      onChange={setChannelId}
                      disabled={!projectId}
                      getValues={() => channels ?? []}
                      getOptionValue={(c) => c.id}
                      getOptionLabel={(c) => `#${c.name}`}
                      placeholder={t("workspace_settings.slack.notifications.modal.channel_placeholder")}
                    >
                      <Select.Trigger<TSlackChannel> id="mx-slack-notification-channel" variant="select-xl">
                        {(selected) => (
                          <span className="grow truncate text-left">
                            {selected[0] ? (
                              `#${selected[0].name}`
                            ) : (
                              <span className="text-placeholder">
                                {t("workspace_settings.slack.notifications.modal.channel_placeholder")}
                              </span>
                            )}
                          </span>
                        )}
                      </Select.Trigger>
                    </Select>
                  )}
                </div>
                <fieldset className="flex flex-col gap-2">
                  <legend className="mb-1.5 text-body-xs-medium text-secondary">
                    {t("workspace_settings.slack.notifications.modal.notify_when")}
                  </legend>
                  {SLACK_NOTIFICATION_EVENTS.map((key) => (
                    <Checkbox
                      key={key}
                      label={t(`workspace_settings.slack.notifications.events_list.${key}`)}
                      checked={events[key]}
                      onCheckedChange={(checked) => setEvents((prev) => ({ ...prev, [key]: checked }))}
                    />
                  ))}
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
              label={t("workspace_settings.slack.notifications.modal.save")}
              loading={isSubmitting}
              disabled={!canSave}
            />
          </DialogActions>
        </form>
      </DialogContent>
    </Dialog>
  );
});
