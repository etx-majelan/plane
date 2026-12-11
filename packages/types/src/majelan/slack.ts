/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// The JSON of the routes in apps/api/plane/majelan/slack/views.py.

export type TSlackProject = { id: string; identifier: string; name: string };

/** A channel linked to the project. */
export type TSlackChannelLink = { id: string; channel_id: string; channel_name: string };

/** A channel the Plane app can see; `project` is the project it is already linked to. */
export type TSlackChannel = { id: string; name: string; is_private: boolean; project: TSlackProject | null };
