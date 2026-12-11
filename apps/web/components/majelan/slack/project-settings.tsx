/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { CloseOutline } from "@makeplane/propel/icons";
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TSlackChannel, TSlackChannelLink } from "@plane/types";
// components
import { SettingsHeading } from "@/components/settings/heading";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { SlackService, slackAvailableChannelsKey, slackChannelsKey } from "@/services/majelan/slack.service";

const slackService = new SlackService();
const SWR_OPTIONS = { shouldRetryOnError: false, revalidateOnFocus: false };

type Props = {
  workspaceSlug: string;
  projectId: string;
};

/** The Slack channels whose reactions and mentions create work items in this project (project admins). */
export const ProjectSlackSettings = observer(function ProjectSlackSettings(props: Props) {
  const { workspaceSlug, projectId } = props;
  const { t } = useTranslation();
  const {
    data: links,
    error,
    mutate,
  } = useSWR<TSlackChannelLink[], TMajelanServiceError>(
    slackChannelsKey(projectId),
    () => slackService.getChannels(workspaceSlug, projectId),
    SWR_OPTIONS
  );
  const { data: channels, mutate: mutateChannels } = useSWR(
    links ? slackAvailableChannelsKey(projectId) : null,
    () => slackService.getAvailableChannels(workspaceSlug, projectId),
    SWR_OPTIONS
  );

  if (error)
    return (
      <p className="text-body-sm-regular text-secondary">
        {t(error.status === 404 ? "project_settings.slack.not_configured" : "project_settings.slack.load_failed")}
      </p>
    );
  if (!links) return null;

  const refresh = () => Promise.all([mutate(), mutateChannels()]);
  const fail = (err: TMajelanServiceError, fallback: string) =>
    setToast({ type: "error", title: t("common.error.label"), message: err?.error ?? t(fallback) });

  const handleAdd = (channel: TSlackChannel) =>
    slackService
      .addChannel(workspaceSlug, projectId, { channel_id: channel.id, channel_name: channel.name })
      .catch((err: TMajelanServiceError & { project?: TSlackChannel["project"] }) =>
        err?.status === 409 && err.project
          ? setToast({
              type: "error",
              title: t("common.error.label"),
              message: t("project_settings.slack.channels.taken", { identifier: err.project.identifier }),
            })
          : fail(err, "project_settings.slack.update_failed")
      )
      .finally(() => void refresh());

  const handleRemove = (linkId: string) =>
    slackService
      .removeChannel(workspaceSlug, projectId, linkId)
      .catch((err: TMajelanServiceError) => fail(err, "project_settings.slack.update_failed"))
      .finally(() => void refresh());

  const available = (channels ?? []).filter((channel) => !links.some((link) => link.channel_id === channel.id));

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-3">
        <SettingsHeading
          variant="h5"
          title={t("project_settings.slack.channels.title")}
          description={t("project_settings.slack.channels.description")}
        />
        <div className="flex flex-wrap items-center gap-2">
          {links.length === 0 && (
            <span className="text-body-xs-regular text-placeholder">{t("project_settings.slack.channels.empty")}</span>
          )}
          {links.map((link) => (
            <span
              key={link.id}
              className="inline-flex items-center gap-1 rounded-md border border-subtle px-2 py-1 text-body-xs-regular"
            >
              <span className="truncate">#{link.channel_name}</span>
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={t("project_settings.slack.channels.remove", { name: link.channel_name })}
                icon={<Icon icon={CloseOutline} />}
                onClick={() => handleRemove(link.id)}
              />
            </span>
          ))}
          {channels && (
            <Select<TSlackChannel>
              getValues={() => available}
              value={null}
              onChange={(id) => {
                const channel = available.find((c) => c.id === id);
                if (channel) void handleAdd(channel);
              }}
              getOptionValue={(channel) => channel.id}
              getOptionLabel={(channel) => `#${channel.name}`}
              getOptionDisabled={(channel) => channel.project !== null}
              getOptionTrailing={(channel) =>
                channel.project ? <span className="text-placeholder">{channel.project.identifier}</span> : undefined
              }
              placeholder={t("project_settings.slack.channels.add")}
            >
              <Select.Trigger variant="select-ghost-md" className="min-h-8">
                {t("project_settings.slack.channels.add")}
              </Select.Trigger>
            </Select>
          )}
        </div>
      </div>
      <div className="flex flex-col gap-3">
        <SettingsHeading
          variant="h5"
          title={t("project_settings.slack.usage.title")}
          description={t("project_settings.slack.usage.description")}
        />
      </div>
    </div>
  );
});
