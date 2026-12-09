/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

export type IEditorExtensionOptions = unknown;

export type TPageCommentHandler = {
  onAddComment: (selection: { from: number; to: number; text: string }) => void;
  onThreadClick: (threadId: string) => void;
};

export type IEditorPropsExtended = { commentHandler?: TPageCommentHandler };

export type ICollaborativeDocumentEditorPropsExtended = unknown;

export type TExtendedEditorCommands = never;

export type TExtendedCommandExtraProps = unknown;

export type TExtendedEditorRefApi = {
  setCommentMark: (threadId: string, range: { from: number; to: number }) => boolean;
  getCommentThreadIds: () => string[];
  scrollToCommentThread: (threadId: string) => void;
  setCommentHighlights: (openIds: string[], activeId: string | null) => void;
};
