/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// The JSON of the routes in apps/api/plane/majelan/slack/views.py and settings_views.py.

export type TSlackProject = { id: string; identifier: string; name: string };

/** A channel linked to the project. */
export type TSlackChannelLink = { id: string; channel_id: string; channel_name: string };

/** A channel the Plane app can see; `project` is the project it is already linked to. */
export type TSlackChannel = { id: string; name: string; is_private: boolean; project: TSlackProject | null };

/** GET `workspaces/<slug>/majelan/slack/`: the workspace's Slack installation and the viewer's own connection. */
export type TSlackWorkspaceSettings = {
  installed: boolean;
  team_name: string | null;
  can_install: boolean;
  connection: { slack_user_id: string; dm_notifications: boolean } | null;
};

export type TSlackNotificationEvents = {
  on_created: boolean;
  on_state_change: boolean;
  on_comment: boolean;
  on_done_or_cancelled: boolean;
};

/** The channel a project posts its activity to. */
export type TSlackProjectNotification = TSlackNotificationEvents & {
  id: string;
  project: TSlackProject;
  channel_id: string;
  channel_name: string;
};

/** GET `.../slack/project-notifications/`; `available_projects` have no channel yet. */
export type TSlackProjectNotifications = {
  notifications: TSlackProjectNotification[];
  available_projects: TSlackProject[];
};
