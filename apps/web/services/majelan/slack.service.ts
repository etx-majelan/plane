/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TSlackChannel, TSlackChannelLink } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { rethrow } from "@/services/majelan/error";

/** SWR keys shared by the settings page's two lists, for `mutate` after a change. */
export const slackChannelsKey = (projectId: string) => ["MX_SLACK_CHANNELS", projectId];
export const slackAvailableChannelsKey = (projectId: string) => ["MX_SLACK_AVAILABLE_CHANNELS", projectId];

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
}
