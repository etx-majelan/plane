/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type {
  TSlackChannel,
  TSlackChannelLink,
  TSlackNotificationEvents,
  TSlackProjectNotification,
  TSlackProjectNotifications,
  TSlackWorkspaceSettings,
} from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "@/services/majelan/error";

/** SWR keys shared by the settings page's two lists, for `mutate` after a change. */
export const slackChannelsKey = (projectId: string) => ["MX_SLACK_CHANNELS", projectId];
export const slackAvailableChannelsKey = (projectId: string) => ["MX_SLACK_AVAILABLE_CHANNELS", projectId];
export const slackWorkspaceKey = (workspaceSlug: string) => ["MX_SLACK_WORKSPACE", workspaceSlug];
export const slackWorkspaceChannelsKey = (workspaceSlug: string) => ["MX_SLACK_WORKSPACE_CHANNELS", workspaceSlug];
export const slackProjectNotificationsKey = (workspaceSlug: string) => ["MX_SLACK_NOTIFICATIONS", workspaceSlug];

/** Full-page OAuth start: the API redirects to Slack, then back to the workspace Slack settings. */
export const slackAuthUrl = (kind: "team" | "user", workspaceSlug: string) =>
  `${API_BASE_URL}/api/majelan/slack/${kind}/auth/?workspace=${encodeURIComponent(workspaceSlug)}`;

export class SlackService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async getChannels(workspaceSlug: string, projectId: string): Promise<TSlackChannelLink[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/slack/channels/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async getAvailableChannels(workspaceSlug: string, projectId: string): Promise<TSlackChannel[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/slack/available-channels/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async addChannel(
    workspaceSlug: string,
    projectId: string,
    data: { channel_id: string; channel_name: string }
  ): Promise<TSlackChannelLink> {
    return this.post(`/api/workspaces/${workspaceSlug}/projects/${projectId}/slack/channels/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async removeChannel(workspaceSlug: string, projectId: string, linkId: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/projects/${projectId}/slack/channels/${linkId}/`)
      .then(() => undefined)
      .catch(rethrow);
  }

  async getWorkspaceSettings(workspaceSlug: string): Promise<TSlackWorkspaceSettings> {
    return this.get(`/api/workspaces/${workspaceSlug}/majelan/slack/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async uninstall(workspaceSlug: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/majelan/slack/`)
      .then(() => undefined)
      .catch(rethrow);
  }

  async updateConnection(workspaceSlug: string, data: { dm_notifications: boolean }): Promise<void> {
    return this.patch(`/api/workspaces/${workspaceSlug}/majelan/slack/connection/`, data)
      .then(() => undefined)
      .catch(rethrow);
  }

  async disconnect(workspaceSlug: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/majelan/slack/connection/`)
      .then(() => undefined)
      .catch(rethrow);
  }

  async getWorkspaceChannels(workspaceSlug: string): Promise<Omit<TSlackChannel, "project">[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/majelan/slack/channels/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async getProjectNotifications(workspaceSlug: string): Promise<TSlackProjectNotifications> {
    return this.get(`/api/workspaces/${workspaceSlug}/majelan/slack/project-notifications/`)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async addProjectNotification(
    workspaceSlug: string,
    data: TSlackNotificationEvents & { project_id: string; channel_id: string; channel_name: string }
  ): Promise<TSlackProjectNotification> {
    return this.post(`/api/workspaces/${workspaceSlug}/majelan/slack/project-notifications/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async updateProjectNotification(
    workspaceSlug: string,
    id: string,
    data: TSlackNotificationEvents
  ): Promise<TSlackProjectNotification> {
    return this.patch(`/api/workspaces/${workspaceSlug}/majelan/slack/project-notifications/${id}/`, data)
      .then((res) => res?.data)
      .catch(rethrow);
  }

  async removeProjectNotification(workspaceSlug: string, id: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/majelan/slack/project-notifications/${id}/`)
      .then(() => undefined)
      .catch(rethrow);
  }
}
