/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import * as Y from "yjs";
import {
  getAllDocumentFormatsFromDocumentEditorBinaryData as formats,
  getBinaryDataFromDocumentEditorHTMLString as toBinary,
  updateDocumentEditorBinaryData as update,
} from "../../server";

const ID = "1f1b0c5e-6a0e-4b3a-9a55-0f3b1d2c4e5f";
const PAGE = [
  "<h2>Plan</h2>",
  '<p>Some <strong>bold</strong> and <span data-text-color="red">red</span> text, <code>code</code>, <a href="https://example.com">a link</a>.</p>',
  '<p>A <span data-comment-thread-id="t1">commented</span> word and <span data-comment-thread-id="t2">another</span>.</p>',
  `<p>Hello <mention-component id="${ID}" entity_identifier="${ID}" entity_name="user_mention"></mention-component></p>`,
  '<ul data-type="taskList"><li data-type="taskItem" data-checked="true"><p>done</p></li><li data-type="taskItem" data-checked="false"><p>todo</p></li></ul>',
  "<ol><li><p>one</p></li><li><p>two</p></li></ol>",
  "<table><tbody><tr><th><p>h1</p></th><th><p>h2</p></th></tr><tr><td><p>a</p></td><td><p>b</p></td></tr></tbody></table>",
  '<pre><code class="language-mermaid">graph TD; A-->B;</code></pre>',
  `<image-component id="${ID}" src="${ID}" width="300px" height="200px" aspectratio="1.5" alignment="left" status="uploaded"></image-component>`,
  `<issue-embed-component id="${ID}" entity_identifier="${ID}" project_identifier="${ID}" workspace_identifier="w" entity_name="issue"></issue-embed-component>`,
  '<div data-block-type="callout-component" data-logo-in-use="emoji" data-emoji-unicode="128161"><p>note</p></div>',
  "<blockquote><p>quote</p></blockquote>",
  "<hr>",
  "<p>The end</p>",
].join("");

const html = (binary: Uint8Array) => formats(binary, true).contentHTML;
const isEmptyUpdate = (bytes: Uint8Array) => {
  const { structs, ds } = Y.decodeUpdate(bytes);
  return structs.length === 0 && ds.clients.size === 0;
};
// How many times applying `bytes` changes a document that already holds `base`
const changes = (base: Uint8Array, bytes: Uint8Array) => {
  const doc = new Y.Doc();
  Y.applyUpdate(doc, base);
  let count = 0;
  doc.on("update", () => count++);
  Y.applyUpdate(doc, bytes);
  return count;
};

// The same document once an editor has opened it: each block carries an id, which the server schema does not know
const withEditorIds = (binary: Uint8Array) => {
  const doc = new Y.Doc();
  Y.applyUpdate(doc, binary);
  blocks(doc).forEach((block, index) => block.setAttribute("id", `block-${index}`));
  return Y.encodeStateAsUpdate(doc);
};
const blocks = (doc: Y.Doc) => doc.getXmlFragment("default").toArray() as Y.XmlElement[];

describe("updateDocumentEditorBinaryData", () => {
  it("keeps the attributes only the editor knows, on changed blocks too", () => {
    const binary = withEditorIds(toBinary("<p>first</p><p>second</p>"));
    const doc = new Y.Doc();
    Y.applyUpdate(doc, update({ binary, html: "<p>first</p><p>second changed</p>" }).binary);
    expect(blocks(doc).map((block) => block.getAttribute("id"))).toEqual(["block-0", "block-1"]);
  });

  it("changes nothing when a page's own HTML comes back", () => {
    const binary = toBinary(PAGE, "Title");
    const page = html(binary);
    const result = update({ binary, html: page, name: "Title" });
    expect(html(result.binary)).toBe(page);
    expect(isEmptyUpdate(result.update)).toBe(true);
  });

  it("keeps a concurrent edit made in an open editor", () => {
    const binary = toBinary("<p>first</p><p>second</p><p>third</p>", "Title");
    const editor = new Y.Doc();
    Y.applyUpdate(editor, binary);
    const first = editor.getXmlFragment("default").get(0) as Y.XmlElement;
    (first.get(0) as Y.XmlText).insert(5, " typed");

    const result = update({ binary, html: "<p>first</p><p>second changed</p><p>third</p><p>new</p>" });
    Y.applyUpdate(editor, result.update);

    const merged = html(Y.encodeStateAsUpdate(editor));
    expect(merged.match(/first typed/g)).toHaveLength(1);
    expect(merged.match(/second changed/g)).toHaveLength(1);
    expect(merged.match(/third/g)).toHaveLength(1);
    expect(merged).toContain("new");
  });

  it("applies twice without duplicating, as two replicas relay it", () => {
    const binary = toBinary("<p>a</p>", "Title");
    const result = update({ binary, html: "<p>a</p><p>b</p>" });
    expect(changes(result.binary, result.update)).toBe(0);
  });

  it("merges into a copy that another server converted from the same HTML", () => {
    const opened = new Y.Doc();
    Y.applyUpdate(opened, toBinary("<p>a</p><p>b</p>", "Title"));
    Y.applyUpdate(
      opened,
      update({ binary: toBinary("<p>a</p><p>b</p>", "Title"), html: "<p>a</p><p>c</p>", name: "New" }).update
    );
    const { contentHTML, titleHTML } = formats(Y.encodeStateAsUpdate(opened), true);
    expect(contentHTML.match(/<p/g)).toHaveLength(2);
    expect(contentHTML).toMatch(/>a<\/p>.*>c<\/p>/);
    expect(titleHTML).toBe("New");
  });

  it("changes the title only", () => {
    const binary = toBinary("<p>body</p>", "Old");
    const result = update({ binary, name: "New name" });
    const { titleHTML, contentHTML } = formats(result.binary, true);
    expect(titleHTML).toBe("New name");
    expect(contentHTML).toBe(html(binary));
    expect(formats(update({ binary, html: "<p>x</p>" }).binary, true).titleHTML).toBe("Old");
  });

  it("puts comment marks back on unchanged text only", () => {
    const binary = toBinary(
      '<p>same</p><p>a <span data-comment-thread-id="t1">b</span> c</p><p>d <span data-comment-thread-id="t2">e</span> f</p>'
    );
    const result = html(update({ binary, html: "<p>new</p><p>a b c</p><p>d e f, changed</p>" }).binary);
    expect(result).toMatch(/a <span[^>]*data-comment-thread-id="t1"[^>]*>b<\/span> c/);
    expect(result).not.toContain('data-comment-thread-id="t2"');
  });

  it("leaves a comment mark where the client moved it", () => {
    const binary = toBinary('<p>a <span data-comment-thread-id="t1">b</span></p><p>z</p>');
    const result = html(update({ binary, html: '<p>a b</p><p><span data-comment-thread-id="t1">z</span></p>' }).binary);
    expect(result.match(/data-comment-thread-id="t1"/g)).toHaveLength(1);
    expect(result).toMatch(/data-comment-thread-id="t1"[^>]*>z/);
  });

  it("clears the body on empty HTML", () => {
    const result = html(update({ binary: toBinary("<p>a</p><p>b</p>"), html: "" }).binary);
    expect(result).not.toContain("a</p>");
    expect(result).not.toContain("b</p>");
  });
});
