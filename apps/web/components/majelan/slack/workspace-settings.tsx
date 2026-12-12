/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { Checkbox } from "@makeplane/propel/components/checkbox";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { DeleteOutline, EditOutline, PlusCircleOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TSlackProjectNotification, TSlackProjectNotifications, TSlackWorkspaceSettings } from "@plane/types";
// components
import { SettingsHeading } from "@/components/settings/heading";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import {
  SlackService,
  slackAuthUrl,
  slackProjectNotificationsKey,
  slackWorkspaceKey,
} from "@/services/majelan/slack.service";
// local imports
import { ProjectNotificationModal, SLACK_NOTIFICATION_EVENTS } from "./project-notification-modal";

const slackService = new SlackService();
const SWR_OPTIONS = { shouldRetryOnError: false, revalidateOnFocus: false };

type Props = {
  workspaceSlug: string;
  isAdmin: boolean;
};

/** Workspace Slack settings: install (admins), personal connection and DMs (everyone), Project Notifications (admins). */
export const WorkspaceSlackSettings = observer(function WorkspaceSlackSettings(props: Props) {
  const { workspaceSlug, isAdmin } = props;
  const { t } = useTranslation();
  // undefined: closed; null: create; a mapping: edit its events.
  const [editing, setEditing] = useState<TSlackProjectNotification | null | undefined>(undefined);
  const {
    data: settings,
    error,
    mutate,
  } = useSWR<TSlackWorkspaceSettings, TMajelanServiceError>(
    slackWorkspaceKey(workspaceSlug),
    () => slackService.getWorkspaceSettings(workspaceSlug),
    SWR_OPTIONS
  );
  // The OAuth callback redirects here with ?slack_error=<code> when an install or connection fails.
  useEffect(() => {
    const url = new URL(window.location.href);
    const code = url.searchParams.get("slack_error");
    if (!code) return;
    setToast({ type: "error", title: t("workspace_settings.slack.oauth_failed"), message: code });
    url.searchParams.delete("slack_error");
    window.history.replaceState(null, "", url.toString());
  }, [t]);
  const { data: notifications, mutate: mutateNotifications } = useSWR<TSlackProjectNotifications>(
    isAdmin && settings?.installed ? slackProjectNotificationsKey(workspaceSlug) : null,
    () => slackService.getProjectNotifications(workspaceSlug),
    SWR_OPTIONS
  );

  if (error) return <p className="text-body-sm-regular text-secondary">{t("workspace_settings.slack.load_failed")}</p>;
  if (!settings) return null;

  const run = (action: Promise<unknown>, refresh: () => Promise<unknown>) =>
    action
      .catch((err: TMajelanServiceError) =>
        setToast({
          type: "error",
          title: t("common.error.label"),
          message: err?.error ?? t("workspace_settings.slack.update_failed"),
        })
      )
      .finally(() => void refresh());
  const goTo = (kind: "team" | "user") => window.location.assign(slackAuthUrl(kind, workspaceSlug));

  return (
    <div className="flex flex-col gap-8">
      {settings.can_install && (
        <div className="flex items-center justify-between gap-4">
          <SettingsHeading
            variant="h5"
            title={t("workspace_settings.slack.installation.title")}
            description={
              settings.installed
                ? t("workspace_settings.slack.installation.installed", { team: settings.team_name ?? "Slack" })
                : t("workspace_settings.slack.installation.not_installed")
            }
          />
          {settings.installed ? (
            <Button
              variant="danger-outline"
              size="md"
              stretch="auto"
              label={t("workspace_settings.slack.installation.uninstall")}
              onClick={() => void run(slackService.uninstall(workspaceSlug), mutate)}
            />
          ) : (
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label={t("workspace_settings.slack.installation.install")}
              onClick={() => goTo("team")}
            />
          )}
        </div>
      )}
      <div className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-4">
          <SettingsHeading
            variant="h5"
            title={t("workspace_settings.slack.personal.title")}
            description={
              !settings.installed
                ? t("workspace_settings.slack.personal.not_installed")
                : settings.connection
                  ? t("workspace_settings.slack.personal.connected")
                  : t("workspace_settings.slack.personal.description")
            }
          />
          {settings.installed &&
            (settings.connection ? (
              <Button
                variant="secondary"
                size="md"
                stretch="auto"
                label={t("workspace_settings.slack.personal.disconnect")}
                onClick={() => void run(slackService.disconnect(workspaceSlug), mutate)}
              />
            ) : (
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                label={t("workspace_settings.slack.personal.connect")}
                onClick={() => goTo("user")}
              />
            ))}
        </div>
        {settings.connection && (
          <Checkbox
            label={t("workspace_settings.slack.personal.dm")}
            checked={settings.connection.dm_notifications}
            onCheckedChange={(checked) =>
              void run(slackService.updateConnection(workspaceSlug, { dm_notifications: checked }), mutate)
            }
          />
        )}
      </div>
      {notifications && (
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-4">
            <SettingsHeading
              variant="h5"
              title={t("workspace_settings.slack.notifications.title")}
              description={t("workspace_settings.slack.notifications.description")}
            />
            <IconButton
              variant="ghost"
              size="md"
              aria-label={t("workspace_settings.slack.notifications.add")}
              icon={<Icon icon={PlusCircleOutline} />}
              disabled={notifications.available_projects.length === 0}
              onClick={() => setEditing(null)}
            />
          </div>
          {notifications.notifications.length === 0 ? (
            <span className="text-body-xs-regular text-placeholder">
              {t("workspace_settings.slack.notifications.empty")}
            </span>
          ) : (
            <table className="w-full text-left text-body-sm-regular">
              <thead className="text-body-xs-medium text-secondary">
                <tr className="border-b border-subtle">
                  <th className="py-2 font-medium">{t("workspace_settings.slack.notifications.project")}</th>
                  <th className="py-2 font-medium">{t("workspace_settings.slack.notifications.channel")}</th>
                  <th className="py-2 font-medium">{t("workspace_settings.slack.notifications.events")}</th>
                  <th className="w-20 py-2" />
                </tr>
              </thead>
              <tbody>
                {notifications.notifications.map((item) => (
                  <tr key={item.id} className="border-b border-subtle">
                    <td className="py-2">{item.project.name}</td>
                    <td className="py-2">#{item.channel_name}</td>
                    <td className="py-2 text-secondary">
                      {SLACK_NOTIFICATION_EVENTS.filter((key) => item[key])
                        .map((key) => t(`workspace_settings.slack.notifications.events_list.${key}`))
                        .join(", ")}
                    </td>
                    <td className="py-2">
                      <div className="flex justify-end gap-1">
                        <IconButton
                          variant="ghost"
                          size="sm"
                          aria-label={t("workspace_settings.slack.notifications.edit", { project: item.project.name })}
                          icon={<Icon icon={EditOutline} />}
                          onClick={() => setEditing(item)}
                        />
                        <IconButton
                          variant="ghost"
                          size="sm"
                          aria-label={t("workspace_settings.slack.notifications.remove", {
                            project: item.project.name,
                          })}
                          icon={<Icon icon={DeleteOutline} />}
                          onClick={() =>
                            void run(
                              slackService.removeProjectNotification(workspaceSlug, item.id),
                              mutateNotifications
                            )
                          }
                        />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
      {editing !== undefined && notifications && (
        <ProjectNotificationModal
          workspaceSlug={workspaceSlug}
          notification={editing}
          availableProjects={notifications.available_projects}
          onClose={() => setEditing(undefined)}
          onSaved={() => void mutateNotifications()}
        />
      )}
    </div>
  );
});
