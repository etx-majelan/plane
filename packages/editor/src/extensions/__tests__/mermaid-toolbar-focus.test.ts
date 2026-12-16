/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Editor, EditorContent } from "@tiptap/react";
import { StarterKit } from "@tiptap/starter-kit";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import type { Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CustomCodeBlockExtension } from "../code";

// Happy DOM cannot lay out SVGs, but Mermaid can still parse the source.
vi.mock("mermaid", async (importOriginal) => {
  const { default: mermaid } = await importOriginal<typeof import("mermaid")>();
  return {
    default: {
      initialize: mermaid.initialize,
      render: async (_id: string, source: string) => {
        await mermaid.parse(source);
        return { svg: '<svg viewBox="0 0 100 100"></svg>' };
      },
    },
  };
});

let editor: Editor;
let container: HTMLDivElement;
let root: Root;
let outside: HTMLButtonElement;

beforeEach(async () => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  container = document.createElement("div");
  outside = document.createElement("button");
  document.body.append(container, outside);
  root = createRoot(container);
  editor = new Editor({
    content: '<pre><code class="language-mermaid"></code></pre><p>Next paragraph</p>',
    extensions: [StarterKit.configure({ codeBlock: false }), CustomCodeBlockExtension],
  });
  await act(async () => root.render(createElement(EditorContent, { editor })));
});

afterEach(async () => {
  await act(async () => root.unmount());
  editor.destroy();
  container.remove();
  outside.remove();
  vi.restoreAllMocks();
  vi.useRealTimers();
  Reflect.deleteProperty(globalThis, "IS_REACT_ACT_ENVIRONMENT");
});

function toolbarButton(label: string) {
  const button = container.querySelector<HTMLButtonElement>(`.code-block button[aria-label="${label}"]`);
  if (!button) throw new Error(`Missing ${label} button`);
  return button;
}

async function editDiagram(source: string) {
  await act(async () => {
    editor.view.focus();
    editor.view.dispatch(editor.state.tr.insertText(source));
  });
}

it("previews the edited diagram when focus leaves the toolbar after copying", async () => {
  const source = "flowchart TD\n  A --> B";
  await editDiagram(source);
  const saved = editor.getJSON();
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  const copy = toolbarButton("Copy code");
  const showCode = toolbarButton("Show code");

  await act(async () => copy.focus());
  expect(editor.isFocused).toBe(false);
  expect(showCode.getAttribute("aria-pressed")).toBe("true");
  await act(async () => showCode.focus());
  expect(showCode.getAttribute("aria-pressed")).toBe("true");
  await act(async () => editor.view.focus());
  expect(showCode.getAttribute("aria-pressed")).toBe("true");

  await act(async () => copy.focus());
  await act(async () => copy.click());
  expect(writeText).toHaveBeenCalledWith(source);
  await act(async () => outside.focus());

  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
  expect(editor.getJSON()).toEqual(saved);
});

it("shows invalid source and a parse error without a visible diagram SVG", async () => {
  const source = "flowchart TD\n  A -->";
  await editDiagram(source);
  await act(async () => outside.focus());
  await act(async () => {
    await vi.runOnlyPendingTimersAsync();
    await vi.dynamicImportSettled();
  });

  const preview = container.querySelector('.mermaid-diagram[data-mermaid-state="error"]');
  expect(preview?.closest("[hidden]")).toBeNull();
  expect(preview?.querySelector(".mermaid-diagram-error-message")?.textContent).toMatch(/parse error/i);
  expect(preview?.querySelector(".mermaid-diagram-source")?.textContent).toBe(source);
  const svg = preview?.querySelector(".mermaid-diagram-canvas svg");
  expect(svg && !svg.closest("[hidden], .hidden") ? svg : null).toBeNull();
});
