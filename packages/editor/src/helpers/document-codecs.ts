/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Buffer } from "buffer";
import type { Extensions, JSONContent } from "@tiptap/core";
import { getSchema } from "@tiptap/core";
import type { Node as ProseMirrorNode, Schema } from "@tiptap/pm/model";
import { Transform } from "@tiptap/pm/transform";
import { prosemirrorJSONToYDoc, prosemirrorToYXmlFragment, yXmlFragmentToProseMirrorRootNode } from "@tiptap/y-tiptap";
import * as Y from "yjs";
// extensions
import type { TDocumentPayload } from "@plane/types";
import { CORE_EXTENSIONS } from "@/constants/extension";
import {
  CoreEditorExtensionsWithoutProps,
  DocumentEditorExtensionsWithoutProps,
} from "@/extensions/core-without-props";
import { TitleExtensions } from "@/extensions/title-extension";
import { sanitizeHTML } from "@plane/utils";

export type HTMLCodec = {
  generateHTML: (doc: JSONContent, extensions: Extensions) => string;
  generateJSON: (html: string, extensions: Extensions) => JSONContent;
};

const generateTitleProsemirrorJson = (text: string): JSONContent => {
  return {
    type: "doc",
    content: [
      {
        type: "heading",
        attrs: { level: 1 },
        ...(text
          ? {
              content: [
                {
                  type: "text",
                  text,
                },
              ],
            }
          : {}),
      },
    ],
  };
};

/** FNV-1a, as an unsigned 32-bit integer */
const hash32 = (text: string) => {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) hash = Math.imul(hash ^ text.charCodeAt(i), 0x01000193);
  return hash >>> 0;
};

/**
 * Like prosemirrorJSONToYDoc, but the same content always gives the same Yjs items. A page without a stored binary
 * is converted by whoever opens it first, and two conversions must merge instead of doubling the text.
 */
const toDeterministicYDoc = (schema: Schema, content: JSONContent, field: string) => {
  const yDoc = new Y.Doc();
  yDoc.clientID = hash32(`${field}:${JSON.stringify(content)}`);
  prosemirrorToYXmlFragment(schema.nodeFromJSON(content), yDoc.getXmlFragment(field));
  return yDoc;
};

/** The text blocks of a document, each with its text (one character per position) and the position of its content */
const textBlocks = (doc: ProseMirrorNode) => {
  const blocks: { node: ProseMirrorNode; start: number; text: string }[] = [];
  doc.descendants((node, pos) => {
    if (!node.isTextblock) return;
    blocks.push({ node, start: pos + 1, text: node.textBetween(0, node.content.size, undefined, "\ufffc") });
  });
  return blocks;
};

const commentThreadIds = (node: ProseMirrorNode) =>
  node.marks.filter((mark) => mark.type.name === CORE_EXTENSIONS.PAGE_COMMENT).map((mark) => mark.attrs.threadId);

/**
 * HTML stored before comment marks passed the API's sanitizer has none, so a client that sends it back would
 * detach every thread. Put the marks of `current` back on the blocks of `next` whose text did not change.
 */
const keepCommentMarks = (current: ProseMirrorNode, next: ProseMirrorNode): ProseMirrorNode => {
  const sent = new Set<string>();
  next.descendants((node) => commentThreadIds(node).forEach((id) => sent.add(id)));
  const starts = new Map<string, number[]>();
  textBlocks(next).forEach(({ text, start }) => starts.set(text, [...(starts.get(text) ?? []), start]));
  const transform = new Transform(next);
  textBlocks(current).forEach(({ node: block, text }) => {
    const start = starts.get(text)?.shift();
    if (start === undefined) return;
    block.forEach((node, offset) =>
      node.marks.forEach((mark) => {
        if (mark.type.name !== CORE_EXTENSIONS.PAGE_COMMENT || sent.has(mark.attrs.threadId)) return;
        transform.addMark(start + offset, start + offset + node.nodeSize, mark);
      })
    );
  });
  return transform.doc;
};

/** Every element of a Yjs fragment, at any depth */
const xmlElements = (parent: Y.XmlFragment): Y.XmlElement[] =>
  parent.toArray().flatMap((child) => (child instanceof Y.XmlElement ? [child].concat(xmlElements(child)) : []));

/**
 * Runs `reconcile` without the attributes only the browser editor knows (block ids, tight lists), then puts them back
 * on the blocks that remain. y-tiptap removes every attribute the new content does not have.
 */
const withoutEditorAttributes = (body: Y.XmlFragment, schema: Schema, reconcile: () => void) => {
  const removed = new Map<Y.XmlElement, [string, string][]>();
  xmlElements(body).forEach((element) => {
    const known = schema.nodes[element.nodeName]?.spec.attrs ?? {};
    const unknown = Object.entries(element.getAttributes() as Record<string, string>).filter(
      ([key]) => !(key in known)
    );
    unknown.forEach(([key]) => element.removeAttribute(key));
    if (unknown.length > 0) removed.set(element, unknown);
  });
  reconcile();
  xmlElements(body).forEach((element) =>
    removed.get(element)?.forEach(([key, value]) => element.setAttribute(key, value))
  );
};

/**
 * Tiptap v3 ships separate browser and server (happy-dom) HTML codecs, so the document helpers are built
 * around whichever one the entry point provides.
 */
export const createDocumentCodecs = ({ generateHTML, generateJSON }: HTMLCodec) => {
  // editor extension configs
  const RICH_TEXT_EDITOR_EXTENSIONS = CoreEditorExtensionsWithoutProps;
  const DOCUMENT_EDITOR_EXTENSIONS = [...CoreEditorExtensionsWithoutProps, ...DocumentEditorExtensionsWithoutProps];
  const TITLE_EDITOR_EXTENSIONS: Extensions = TitleExtensions;
  // editor schemas
  const richTextEditorSchema = getSchema(RICH_TEXT_EDITOR_EXTENSIONS);
  const documentEditorSchema = getSchema(DOCUMENT_EDITOR_EXTENSIONS);
  const titleEditorSchema = getSchema(TITLE_EDITOR_EXTENSIONS);

  /**
   * @description apply updates to a doc and return the updated doc in binary format
   * @param {Uint8Array} document
   * @param {Uint8Array} updates
   * @returns {Uint8Array}
   */
  const applyUpdates = (document: Uint8Array, updates?: Uint8Array): Uint8Array => {
    const yDoc = new Y.Doc();
    Y.applyUpdate(yDoc, document);
    if (updates) {
      Y.applyUpdate(yDoc, updates);
    }

    const encodedDoc = Y.encodeStateAsUpdate(yDoc);
    return encodedDoc;
  };

  /**
   * @description this function encodes binary data to base64 string
   * @param {Uint8Array} document
   * @returns {string}
   */
  const convertBinaryDataToBase64String = (document: Uint8Array): string => Buffer.from(document).toString("base64");

  /**
   * @description this function decodes base64 string to binary data
   * @param {string} document
   * @returns {Buffer<ArrayBuffer>}
   */
  const convertBase64StringToBinaryData = (document: string): Buffer<ArrayBuffer> => Buffer.from(document, "base64");

  /**
   * @description this function generates the binary equivalent of html content for the rich text editor
   * @param {string} descriptionHTML
   * @returns {Uint8Array}
   */
  const getBinaryDataFromRichTextEditorHTMLString = (descriptionHTML: string): Uint8Array => {
    // convert HTML to JSON
    const contentJSON = generateJSON(descriptionHTML ?? "<p></p>", RICH_TEXT_EDITOR_EXTENSIONS);
    // convert JSON to Y.Doc format
    const transformedData = prosemirrorJSONToYDoc(richTextEditorSchema, contentJSON, "default");
    // convert Y.Doc to Uint8Array format
    const encodedData = Y.encodeStateAsUpdate(transformedData);
    return encodedData;
  };

  /**
   * @description this function generates the binary equivalent of html content for the document editor
   * @param {string} descriptionHTML - The HTML content to convert
   * @param {string} [title] - Optional title to append to the document
   * @returns {Uint8Array}
   */
  const getBinaryDataFromDocumentEditorHTMLString = (descriptionHTML: string, title?: string): Uint8Array => {
    // convert HTML to JSON
    const contentJSON = generateJSON(descriptionHTML ?? "<p></p>", DOCUMENT_EDITOR_EXTENSIONS);
    // convert JSON to Y.Doc format
    const transformedData = toDeterministicYDoc(documentEditorSchema, contentJSON, "default");

    // If title is provided, merge it into the document
    if (title != null) {
      const titleJSON = generateTitleProsemirrorJson(title);
      const titleField = toDeterministicYDoc(documentEditorSchema, titleJSON, "title");
      // Encode the title YDoc to updates and apply them to the main document
      const titleUpdates = Y.encodeStateAsUpdate(titleField);
      Y.applyUpdate(transformedData, titleUpdates);
    }

    // convert Y.Doc to Uint8Array format
    const encodedData = Y.encodeStateAsUpdate(transformedData);
    return encodedData;
  };

  /**
   * @description this function generates all document formats for the provided binary data for the rich text editor
   * @param {Uint8Array} description
   * @returns
   */
  const getAllDocumentFormatsFromRichTextEditorBinaryData = (
    description: Uint8Array
  ): {
    contentBinaryEncoded: string;
    contentJSON: object;
    contentHTML: string;
  } => {
    // encode binary description data
    const base64Data = convertBinaryDataToBase64String(description);
    const yDoc = new Y.Doc();
    Y.applyUpdate(yDoc, description);
    // convert to JSON
    const type = yDoc.getXmlFragment("default");
    const contentJSON = yXmlFragmentToProseMirrorRootNode(type, richTextEditorSchema).toJSON();
    // convert to HTML
    const contentHTML = generateHTML(contentJSON, RICH_TEXT_EDITOR_EXTENSIONS);

    return {
      contentBinaryEncoded: base64Data,
      contentJSON,
      contentHTML,
    };
  };

  /**
   * @description this function generates all document formats for the provided binary data for the document editor
   * @param {Uint8Array} description
   * @returns
   */
  const getAllDocumentFormatsFromDocumentEditorBinaryData = (
    description: Uint8Array,
    updateTitle: boolean
  ): {
    contentBinaryEncoded: string;
    contentJSON: object;
    contentHTML: string;
    titleHTML?: string;
  } => {
    // encode binary description data
    const base64Data = convertBinaryDataToBase64String(description);
    const yDoc = new Y.Doc();
    Y.applyUpdate(yDoc, description);
    // convert to JSON
    const type = yDoc.getXmlFragment("default");
    const contentJSON = yXmlFragmentToProseMirrorRootNode(type, documentEditorSchema).toJSON();
    // convert to HTML
    const contentHTML = generateHTML(contentJSON, DOCUMENT_EDITOR_EXTENSIONS);

    if (updateTitle) {
      const title = yDoc.getXmlFragment("title");
      const titleJSON = yXmlFragmentToProseMirrorRootNode(title, documentEditorSchema).toJSON();
      const titleHTML = extractTextFromHTML(generateHTML(titleJSON, DOCUMENT_EDITOR_EXTENSIONS));

      return {
        contentBinaryEncoded: base64Data,
        contentJSON,
        contentHTML,
        titleHTML,
      };
    } else {
      return {
        contentBinaryEncoded: base64Data,
        contentJSON,
        contentHTML,
      };
    }
  };

  type TUpdateDocumentEditorBinaryDataArgs = {
    /** The stored document */
    binary: Uint8Array;
    /** The new body, left as it is when undefined */
    html?: string;
    /** The new title, left as it is when undefined */
    name?: string;
  };

  /**
   * @description Changes the body and/or the title of a stored document in place: what did not change keeps its Yjs
   * identity, so the returned `update` merges into the copies open in editors.
   */
  const updateDocumentEditorBinaryData = ({
    binary,
    html,
    name,
  }: TUpdateDocumentEditorBinaryDataArgs): { binary: Uint8Array; update: Uint8Array } => {
    const yDoc = new Y.Doc();
    Y.applyUpdate(yDoc, binary);
    const stateBefore = Y.encodeStateVector(yDoc);
    if (html !== undefined) {
      const body = yDoc.getXmlFragment("default");
      const current = yXmlFragmentToProseMirrorRootNode(body, documentEditorSchema);
      const next = documentEditorSchema.nodeFromJSON(generateJSON(html || "<p></p>", DOCUMENT_EDITOR_EXTENSIONS));
      yDoc.transact(() =>
        withoutEditorAttributes(body, documentEditorSchema, () =>
          prosemirrorToYXmlFragment(keepCommentMarks(current, next), body)
        )
      );
    }
    if (name !== undefined) {
      prosemirrorToYXmlFragment(
        titleEditorSchema.nodeFromJSON(generateTitleProsemirrorJson(name)),
        yDoc.getXmlFragment("title")
      );
    }
    return { binary: Y.encodeStateAsUpdate(yDoc), update: Y.encodeStateAsUpdate(yDoc, stateBefore) };
  };

  type TConvertHTMLDocumentToAllFormatsArgs = {
    document_html: string;
    variant: "rich" | "document";
  };

  /**
   * @description Converts HTML content to all supported document formats (JSON, HTML, and binary)
   * @param {TConvertHTMLDocumentToAllFormatsArgs} args - Arguments containing HTML content and variant type
   * @param {string} args.document_html - The HTML content to convert
   * @param {"rich" | "document"} args.variant - The type of editor variant to use for conversion
   * @returns {TDocumentPayload} Object containing the document in all supported formats
   * @throws {Error} If an invalid variant is provided
   */
  const convertHTMLDocumentToAllFormats = (args: TConvertHTMLDocumentToAllFormatsArgs): TDocumentPayload => {
    const { document_html, variant } = args;

    let allFormats: TDocumentPayload;

    if (variant === "rich") {
      // Convert HTML to binary format for rich text editor
      const contentBinary = getBinaryDataFromRichTextEditorHTMLString(document_html);
      // Generate all document formats from the binary data
      const { contentBinaryEncoded, contentHTML, contentJSON } =
        getAllDocumentFormatsFromRichTextEditorBinaryData(contentBinary);
      allFormats = {
        description_json: contentJSON,
        description_html: contentHTML,
        description_binary: contentBinaryEncoded,
      };
    } else if (variant === "document") {
      // Convert HTML to binary format for document editor
      const contentBinary = getBinaryDataFromDocumentEditorHTMLString(document_html);
      // Generate all document formats from the binary data
      const { contentBinaryEncoded, contentHTML, contentJSON } = getAllDocumentFormatsFromDocumentEditorBinaryData(
        contentBinary,
        false
      );
      allFormats = {
        description_json: contentJSON,
        description_html: contentHTML,
        description_binary: contentBinaryEncoded,
      };
    } else {
      throw new Error(`Invalid variant provided: ${variant}`);
    }

    return allFormats;
  };

  const extractTextFromHTML = (html: string): string => {
    // Use DOMPurify to safely extract text and remove all HTML tags
    // This is more secure than regex as it handles edge cases and prevents injection
    // Note: sanitizeHTML trims whitespace, which is acceptable for title extraction
    const sanitizedText = sanitizeHTML(html); // sanitize the string to remove all HTML tags
    return sanitizedText.trim() || ""; // trim the string to remove leading and trailing whitespaces
  };

  return {
    TITLE_EDITOR_EXTENSIONS,
    applyUpdates,
    convertBinaryDataToBase64String,
    convertBase64StringToBinaryData,
    getBinaryDataFromRichTextEditorHTMLString,
    generateTitleProsemirrorJson,
    getBinaryDataFromDocumentEditorHTMLString,
    getAllDocumentFormatsFromRichTextEditorBinaryData,
    getAllDocumentFormatsFromDocumentEditorBinaryData,
    updateDocumentEditorBinaryData,
    convertHTMLDocumentToAllFormats,
    extractTextFromHTML,
  };
};
