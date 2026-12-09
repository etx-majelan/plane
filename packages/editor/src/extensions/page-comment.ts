/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Mark, mergeAttributes } from "@tiptap/core";
import type { Editor } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { CORE_EXTENSIONS } from "@/constants/extension";
import { scrollToNodeViaDOMCoordinates } from "@/helpers/scroll-to-node";
import type { TExtendedEditorRefApi, TPageCommentHandler } from "@/types";

type TRange = { from: number; to: number };
// `orig` is the range as handed to onAddComment, so setCommentMark can tell it from an unrelated one.
type TPending = { orig: TRange; cur: TRange } | null;
type THighlights = { openIds: string[]; activeId: string | null };

const pendingKey = new PluginKey<TPending>("pageCommentPending");
const highlightKey = new PluginKey<THighlights>("pageCommentHighlights");

const threadIdsAt = (editor: Editor): { id: string; from: number; to: number }[] => {
  const found: { id: string; from: number; to: number }[] = [];
  editor.state.doc.descendants((node, pos) => {
    node.marks.forEach((mark) => {
      if (mark.type.name === CORE_EXTENSIONS.PAGE_COMMENT && mark.attrs.threadId) {
        found.push({ id: mark.attrs.threadId, from: pos, to: pos + node.nodeSize });
      }
    });
  });
  return found;
};

// The title editor has no such mark: its comment methods do nothing.
export const getPageCommentApi = (editor: Editor | null): TExtendedEditorRefApi =>
  !editor?.schema.marks[CORE_EXTENSIONS.PAGE_COMMENT]
    ? {
        setCommentMark: () => false,
        getCommentThreadIds: () => [],
        scrollToCommentThread: () => {},
        setCommentHighlights: () => {},
      }
    : {
        setCommentMark: (threadId, range) => {
          const { state, view } = editor;
          const pending = pendingKey.getState(state);
          const { from, to } =
            pending && pending.orig.from === range.from && pending.orig.to === range.to ? pending.cur : range;
          if (from >= to || to > state.doc.content.size) return false;
          // dispatched straight to the view: works while the editor is not editable
          view.dispatch(
            state.tr
              .addMark(from, to, state.schema.marks[CORE_EXTENSIONS.PAGE_COMMENT].create({ threadId }))
              .setMeta(pendingKey, null)
          );
          return true;
        },
        getCommentThreadIds: () => [...new Set(threadIdsAt(editor).map(({ id }) => id))],
        scrollToCommentThread: (threadId) => {
          const hit = threadIdsAt(editor).find(({ id }) => id === threadId);
          if (hit) scrollToNodeViaDOMCoordinates(editor, hit.from);
        },
        setCommentHighlights: (openIds, activeId) =>
          editor.view.dispatch(editor.state.tr.setMeta(highlightKey, { openIds, activeId })),
      };

declare module "@tiptap/core" {
  interface Commands<ReturnType> {
    pageComment: {
      /** Remember the selection and hand it to the comment handler. */
      startPageComment: () => ReturnType;
    };
  }
}

// Ships one release before any comment UI, so every open tab already knows the mark: y-tiptap drops a whole
// Y.XmlText that carries an unknown mark.
export const PageCommentMark = Mark.create<{ commentHandler?: TPageCommentHandler }>({
  name: CORE_EXTENSIONS.PAGE_COMMENT,
  inclusive: false,
  excludes: "",

  addOptions() {
    return { commentHandler: undefined };
  },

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

  addCommands() {
    return {
      startPageComment:
        () =>
        ({ state, dispatch }) => {
          const { commentHandler } = this.options;
          const { from, to, empty } = state.selection;
          if (!commentHandler || empty) return false;
          let blocked = false;
          state.doc.nodesBetween(from, to, (node) => {
            if (
              node.type.name === CORE_EXTENSIONS.CODE_BLOCK ||
              node.marks.some((m) => m.type.name === CORE_EXTENSIONS.CODE_INLINE)
            )
              blocked = true;
          });
          if (blocked) return false;
          if (dispatch) {
            const range = { from, to };
            dispatch(state.tr.setMeta(pendingKey, { orig: range, cur: range }));
            commentHandler.onAddComment({ ...range, text: state.doc.textBetween(from, to, "\n") });
          }
          return true;
        },
    };
  },

  addKeyboardShortcuts() {
    return { "Mod-Alt-m": () => this.editor.commands.startPageComment() };
  },

  addProseMirrorPlugins() {
    const { commentHandler } = this.options;
    return [
      new Plugin<TPending>({
        key: pendingKey,
        state: {
          init: () => null,
          apply: (tr, pending) => {
            if (tr.getMeta(pendingKey) !== undefined) return tr.getMeta(pendingKey);
            if (!pending || !tr.docChanged) return pending;
            return {
              orig: pending.orig,
              cur: { from: tr.mapping.map(pending.cur.from, 1), to: tr.mapping.map(pending.cur.to, -1) },
            };
          },
        },
      }),
      new Plugin<THighlights>({
        key: highlightKey,
        state: {
          init: () => ({ openIds: [], activeId: null }),
          apply: (tr, value) => tr.getMeta(highlightKey) ?? value,
        },
        props: {
          decorations(state) {
            const { openIds, activeId } = highlightKey.getState(state)!;
            const decorations: Decoration[] = [];
            state.doc.descendants((node, pos) => {
              node.marks.forEach((mark) => {
                const id = mark.attrs.threadId;
                if (mark.type.name !== CORE_EXTENSIONS.PAGE_COMMENT || !openIds.includes(id)) return;
                decorations.push(
                  Decoration.inline(pos, pos + node.nodeSize, {
                    class: id === activeId ? "page-comment page-comment--active" : "page-comment",
                    // the decoration wraps the mark's span, so the click handler needs the id on its own element
                    "data-comment-thread-id": id,
                  })
                );
              });
            });
            return DecorationSet.create(state.doc, decorations);
          },
          handleClick(_view, _pos, event) {
            const span = (event.target as HTMLElement | null)?.closest?.(".page-comment[data-comment-thread-id]");
            const id = span?.getAttribute("data-comment-thread-id");
            if (!id || !commentHandler) return false;
            commentHandler.onThreadClick(id);
            return false;
          },
        },
      }),
    ];
  },
});
