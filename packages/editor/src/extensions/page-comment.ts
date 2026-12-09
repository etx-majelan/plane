/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Mark, mergeAttributes } from "@tiptap/core";
import type { Editor } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import {
  absolutePositionToRelativePosition,
  relativePositionToAbsolutePosition,
  ySyncPluginKey,
} from "@tiptap/y-tiptap";
import type { EditorState } from "@tiptap/pm/state";
import type * as Y from "yjs";
import { CORE_EXTENSIONS } from "@/constants/extension";
import { scrollToNodeViaDOMCoordinates } from "@/helpers/scroll-to-node";
import type { TExtendedEditorRefApi, TPageCommentHandler } from "@/types";

type TRange = { from: number; to: number };
// `orig` is the range as handed to onAddComment, so setCommentMark can tell it from an unrelated one.
// `rel` (collaborative editors only): a remote change reaches ProseMirror as a whole-document replace that
// collapses mapped positions, so the range is kept as Yjs relative positions instead.
type TPending = { orig: TRange; cur: TRange; rel?: { from: Y.RelativePosition; to: Y.RelativePosition } } | null;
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
const currentPendingRange = (state: EditorState, pending: NonNullable<TPending>): TRange => {
  const sync = ySyncPluginKey.getState(state);
  if (!pending.rel || !sync) return pending.cur;
  const resolve = (rel: Y.RelativePosition) =>
    relativePositionToAbsolutePosition(sync.doc, sync.type, rel, sync.binding.mapping);
  const from = resolve(pending.rel.from);
  const to = resolve(pending.rel.to);
  // null: the text is gone, an empty range makes the caller give up
  return from === null || to === null ? { from: 0, to: 0 } : { from, to };
};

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
            pending && pending.orig.from === range.from && pending.orig.to === range.to
              ? currentPendingRange(state, pending)
              : range;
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
  interface Storage {
    pageComment: { commentHandler?: TPageCommentHandler };
  }
  interface Commands<ReturnType> {
    pageComment: {
      /** Remember the selection and hand it to the comment handler. */
      startPageComment: () => ReturnType;
    };
  }
}

// Ships one release before any comment UI, so every open tab already knows the mark: y-tiptap drops a whole
// Y.XmlText that carries an unknown mark.
export const PageCommentMark = Mark.create<unknown, { commentHandler?: TPageCommentHandler }>({
  name: CORE_EXTENSIONS.PAGE_COMMENT,
  inclusive: false,
  excludes: "",

  // Kept in storage, not options: the editor outlives the handler, which useEditor refreshes on every change.
  addStorage() {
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
          const { commentHandler } = this.storage;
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
          const text = state.doc.textBetween(from, to, "\n");
          // a block picked from the block menu may hold no text (an image, a divider)
          if (blocked || !text.trim()) return false;
          if (dispatch) {
            const range = { from, to };
            const sync = ySyncPluginKey.getState(state);
            const rel = sync && {
              from: absolutePositionToRelativePosition(from, sync.type, sync.binding.mapping),
              to: absolutePositionToRelativePosition(to, sync.type, sync.binding.mapping),
            };
            dispatch(state.tr.setMeta(pendingKey, { orig: range, cur: range, rel }));
            commentHandler.onAddComment({ ...range, text });
          }
          return true;
        },
    };
  },

  addKeyboardShortcuts() {
    return { "Mod-Alt-m": () => this.editor.commands.startPageComment() };
  },

  addProseMirrorPlugins() {
    const storage = this.storage;
    return [
      new Plugin<TPending>({
        key: pendingKey,
        state: {
          init: () => null,
          apply: (tr, pending) => {
            if (tr.getMeta(pendingKey) !== undefined) return tr.getMeta(pendingKey);
            if (!pending || !tr.docChanged) return pending;
            return {
              ...pending,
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
            if (!id || !storage.commentHandler) return false;
            storage.commentHandler.onThreadClick(id);
            return false;
          },
        },
      }),
    ];
  },
});
