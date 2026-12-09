/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Editor } from "@tiptap/core";
import { Collaboration } from "@tiptap/extension-collaboration";
import { StarterKit } from "@tiptap/starter-kit";
import * as Y from "yjs";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getAllDocumentFormatsFromDocumentEditorBinaryData,
  getBinaryDataFromDocumentEditorHTMLString,
} from "../../server";
import { getEditorRefHelpers } from "@/helpers/editor-ref";
import { PageCommentMark } from "../page-comment";

describe("PageCommentMark", () => {
  let editor: Editor;
  const createEditor = (content: string) => {
    editor = new Editor({
      element: document.createElement("div"),
      content,
      extensions: [StarterKit, PageCommentMark],
    });
    return editor;
  };
  afterEach(() => editor.destroy());

  it("round-trips through HTML", () => {
    createEditor('<p>a <span data-comment-thread-id="t1">b</span> c</p>');
    expect(editor.getHTML()).toContain('data-comment-thread-id="t1"');
  });

  it("keeps two overlapping threads", () => {
    createEditor('<p>a <span data-comment-thread-id="t1"><span data-comment-thread-id="t2">b</span></span> c</p>');
    const text = editor.state.doc.nodeAt(3);
    expect(text?.text).toBe("b");
    expect(text?.marks.map((mark) => mark.attrs.threadId).toSorted()).toEqual(["t1", "t2"]);
  });

  it("survives the server codecs", () => {
    const html = '<p>a <span data-comment-thread-id="t1">b</span> c</p>';
    const binary = getBinaryDataFromDocumentEditorHTMLString(html);
    const { contentHTML } = getAllDocumentFormatsFromDocumentEditorBinaryData(binary, false);
    expect(contentHTML).toContain("b</span>");
    expect(contentHTML).toContain('data-comment-thread-id="t1"');
  });

  it("starts a thread on a whole block, but not on one without text", () => {
    createEditor("<p>first block</p><hr><p>x</p>");
    const onAddComment = vi.fn();
    editor.storage.pageComment.commentHandler = { onAddComment, onThreadClick: vi.fn() };
    editor.commands.setNodeSelection(0);
    expect(editor.commands.startPageComment()).toBe(true);
    expect(onAddComment).toHaveBeenCalledWith({ from: 0, to: 13, text: "first block" });
    editor.commands.setNodeSelection(13);
    expect(editor.can().startPageComment()).toBe(false);
  });

  it("keeps the colour and the thread of one span in the full schema", () => {
    const html = '<p>a <span data-text-color="red" data-comment-thread-id="t1">b</span> c</p>';
    const { contentHTML } = getAllDocumentFormatsFromDocumentEditorBinaryData(
      getBinaryDataFromDocumentEditorHTMLString(html),
      false
    );
    expect(contentHTML).toContain('data-comment-thread-id="t1"');
    expect(contentHTML).toContain('data-text-color="red"');
  });

  it("keeps nested threads in the full schema", () => {
    const html = '<p>a <span data-comment-thread-id="t1"><span data-comment-thread-id="t2">b</span></span> c</p>';
    const { contentHTML } = getAllDocumentFormatsFromDocumentEditorBinaryData(
      getBinaryDataFromDocumentEditorHTMLString(html),
      false
    );
    expect(contentHTML).toContain('data-comment-thread-id="t1"');
    expect(contentHTML).toContain('data-comment-thread-id="t2"');
  });

  it("does not extend when typing at its end", () => {
    createEditor('<p>a <span data-comment-thread-id="t1">b</span></p>');
    editor.commands.setTextSelection(4);
    editor.commands.insertContent("x");
    const typed = editor.state.doc.nodeAt(4);
    expect(typed?.text).toContain("x");
    expect(typed?.marks.some((mark) => mark.type.name === "pageComment")).toBe(false);
  });
});

describe("page comment editor API", () => {
  let editor: Editor;
  const onAddComment = vi.fn();
  const onThreadClick = vi.fn();
  const create = (content: string, editable = true) => {
    editor = new Editor({
      element: document.createElement("div"),
      content,
      editable,
      extensions: [StarterKit, PageCommentMark],
    });
    editor.storage.pageComment.commentHandler = { onAddComment, onThreadClick };
    return getEditorRefHelpers({ editor, getEditorMetaData: () => ({}) as never, provider: undefined });
  };
  afterEach(() => {
    editor.destroy();
    vi.clearAllMocks();
  });

  it("sets the mark on a non-editable editor", () => {
    const api = create("<p>hello world</p>", false);
    expect(api.setCommentMark("t1", { from: 1, to: 6 })).toBe(true);
    expect(editor.getHTML()).toContain('<span data-comment-thread-id="t1">hello</span>');
  });

  it("maps the pending range through later edits", () => {
    const api = create("<p>hello world</p>");
    editor.commands.setTextSelection({ from: 7, to: 12 });
    expect(editor.commands.startPageComment()).toBe(true);
    expect(onAddComment).toHaveBeenCalledWith({ from: 7, to: 12, text: "world" });
    editor.commands.insertContentAt(1, "ab");
    expect(api.setCommentMark("t1", { from: 7, to: 12 })).toBe(true);
    expect(editor.getHTML()).toContain('<span data-comment-thread-id="t1">world</span>');
  });

  it("returns false when the range was deleted", () => {
    const api = create("<p>hello world</p>");
    editor.commands.setTextSelection({ from: 7, to: 12 });
    editor.commands.startPageComment();
    editor.commands.deleteRange({ from: 6, to: 12 });
    expect(api.setCommentMark("t1", { from: 7, to: 12 })).toBe(false);
    expect(editor.getHTML()).not.toContain("data-comment-thread-id");
  });

  it("does not start a comment in a code block", () => {
    create("<pre><code>code</code></pre>");
    editor.commands.setTextSelection({ from: 1, to: 4 });
    expect(editor.commands.startPageComment()).toBe(false);
    expect(onAddComment).not.toHaveBeenCalled();
  });

  it("lists thread ids once, in document order", () => {
    const api = create(
      '<p><span data-comment-thread-id="b">x</span> <span data-comment-thread-id="a">y</span> <span data-comment-thread-id="b">z</span></p>'
    );
    expect(api.getCommentThreadIds()).toEqual(["b", "a"]);
  });

  it("ignores foreign thread ids when highlighting", () => {
    const api = create('<p><span data-comment-thread-id="t1">x</span> <span data-comment-thread-id="t9">y</span></p>');
    api.setCommentHighlights(["t1"], "t1");
    const marked = editor.view.dom.querySelectorAll(".page-comment");
    expect(marked).toHaveLength(1);
    expect(marked[0].textContent).toBe("x");
    expect(marked[0].classList.contains("page-comment--active")).toBe(true);
  });

  it("reports a click on a highlighted thread", () => {
    const api = create('<p><span data-comment-thread-id="t1">x</span></p>');
    api.setCommentHighlights(["t1"], null);
    const target = editor.view.dom.querySelector(".page-comment") as HTMLElement;
    editor.view.someProp("handleClick", (f) => f(editor.view, 1, { target } as unknown as MouseEvent));
    expect(onThreadClick).toHaveBeenCalledWith("t1");
  });
});

describe("page comment range in a collaborative editor", () => {
  it("survives a remote edit and gives up on deleted text", () => {
    const ydoc = new Y.Doc();
    const make = () =>
      new Editor({
        element: document.createElement("div"),
        extensions: [
          StarterKit.configure({ undoRedo: false }),
          PageCommentMark,
          Collaboration.configure({ document: ydoc }),
        ],
      });
    const editor = make();
    const onAddComment = vi.fn();
    editor.storage.pageComment.commentHandler = { onAddComment, onThreadClick: vi.fn() };
    editor.commands.setContent("<p>hello world</p>");
    const api = getEditorRefHelpers({ editor, getEditorMetaData: () => ({}) as never, provider: undefined });

    editor.commands.setTextSelection({ from: 7, to: 12 });
    editor.commands.startPageComment();
    // remote-style edit: another origin inserts at the start; the view gets a whole-document replace
    const paragraph = ydoc.getXmlFragment("default").get(0) as Y.XmlElement;
    const text = paragraph.get(0) as Y.XmlText;
    ydoc.transact(() => text.insert(0, "ab"), "remote");
    expect(api.setCommentMark("t1", { from: 7, to: 12 })).toBe(true);
    expect(editor.getHTML()).toContain('<span data-comment-thread-id="t1">world</span>');

    editor.commands.setTextSelection({ from: 3, to: 8 });
    editor.commands.startPageComment();
    ydoc.transact(() => text.delete(0, 12), "remote");
    expect(api.setCommentMark("t2", { from: 3, to: 8 })).toBe(false);
    editor.destroy();
  });
});
