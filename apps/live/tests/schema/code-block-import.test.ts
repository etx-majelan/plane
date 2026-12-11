/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import { convertHTMLDocumentToAllFormats } from "@plane/editor/server";

type TNode = { type?: string; attrs?: Record<string, unknown>; content?: TNode[] };

const findCodeBlocks = (node: TNode): TNode[] => [
  ...(node.type === "codeBlock" ? [node] : []),
  ...(node.content ?? []).flatMap(findCodeBlocks),
];

const importCodeBlocks = (html: string, variant: "rich" | "document") =>
  findCodeBlocks(convertHTMLDocumentToAllFormats({ document_html: html, variant }).description_json as TNode);

describe("Live HTML import of code blocks", () => {
  it.each(["rich", "document"] as const)("keeps language-mermaid from <pre><code> (%s editor)", (variant) => {
    const blocks = importCodeBlocks('<pre><code class="language-mermaid">graph TD; A-->B;</code></pre>', variant);
    expect(blocks).toHaveLength(1);
    expect(blocks[0].attrs?.language).toBe("mermaid");
    expect(blocks[0].content?.[0]).toMatchObject({ type: "text", text: "graph TD; A-->B;" });
  });

  it("keeps the language of other code blocks", () => {
    const blocks = importCodeBlocks('<pre><code class="language-typescript">const a = 1;</code></pre>', "document");
    expect(blocks[0].attrs?.language).toBe("typescript");
  });

  it("gives no language to a code block without a language class", () => {
    const blocks = importCodeBlocks("<pre><code>plain</code></pre>", "document");
    expect(blocks).toHaveLength(1);
    expect(blocks[0].attrs?.language ?? null).toBeNull();
  });
});
