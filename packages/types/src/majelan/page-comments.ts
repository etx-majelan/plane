/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// The JSON of the session routes in apps/api/plane/majelan/pages/comment_views.py.

export type TPageComment = {
  id: string;
  comment_html: string;
  created_by: string | null;
  created_at: string;
  edited_at: string | null;
};

export type TPageCommentThread = {
  id: string;
  /** The commented passage as it was when the thread was opened. */
  quote: string;
  created_by: string | null;
  created_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
  comments: TPageComment[];
};
