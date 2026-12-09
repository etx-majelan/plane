/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Mark, mergeAttributes } from "@tiptap/core";
import { CORE_EXTENSIONS } from "@/constants/extension";

// Ships one release before any comment UI, so every open tab already knows the mark: y-tiptap drops a whole
// Y.XmlText that carries an unknown mark.
export const PageCommentMark = Mark.create({
  name: CORE_EXTENSIONS.PAGE_COMMENT,
  inclusive: false,
  excludes: "",

  addAttributes() {
    return {
      threadId: {
        default: null,
        parseHTML: (element: HTMLElement) => element.getAttribute("data-comment-thread-id"),
        renderHTML: (attributes: { threadId: string | null }) =>
          attributes.threadId ? { "data-comment-thread-id": attributes.threadId } : {},
      },
    };
  },

  parseHTML() {
    // customColor's getAttrs never returns false, so it claims every span: outrank it.
    return [{ tag: "span[data-comment-thread-id]", priority: 100, consuming: false }];
  },

  renderHTML({ HTMLAttributes }) {
    return ["span", mergeAttributes(HTMLAttributes), 0];
  },
});
