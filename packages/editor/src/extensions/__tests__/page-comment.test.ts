/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Editor } from "@tiptap/core";
import { StarterKit } from "@tiptap/starter-kit";
import { afterEach, describe, expect, it } from "vitest";
import {
  getAllDocumentFormatsFromDocumentEditorBinaryData,
  getBinaryDataFromDocumentEditorHTMLString,
} from "../../server";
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
