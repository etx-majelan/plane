/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Editor, EditorContent } from "@tiptap/react";
import { StarterKit } from "@tiptap/starter-kit";
import { act, createElement } from "react";
import type { Root } from "react-dom/client";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CustomCodeBlockExtension } from "../code";
import { getSlashCommandFilteredSections } from "../slash-commands/command-items-list";

// Keep the real parser; Happy DOM cannot lay out Mermaid's SVG.
vi.mock("mermaid", async (importOriginal) => {
  const { default: mermaid } = await importOriginal<typeof import("mermaid")>();
  return {
    default: {
      initialize: mermaid.initialize,
      render: async (_id: string, source: string) => {
        await mermaid.parse(source);
        return { svg: `<svg viewBox="0 0 100 100"><text>${source}</text></svg>` };
      },
    },
  };
});

const flowchart = "flowchart TD\n  A --> B";
const diagramHTML = `<pre><code class="language-mermaid">${flowchart}</code></pre>`;

let editor: Editor;
let container: HTMLDivElement;
let root: Root;
let outside: HTMLButtonElement;

beforeEach(() => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  container = document.createElement("div");
  outside = document.createElement("button");
  document.body.append(container, outside);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  editor.destroy();
  container.remove();
  outside.remove();
  vi.useRealTimers();
  Reflect.deleteProperty(globalThis, "IS_REACT_ACT_ENVIRONMENT");
});

async function mountEditor(content: string, editable = true) {
  editor = new Editor({
    content,
    editable,
    extensions: [StarterKit.configure({ codeBlock: false }), CustomCodeBlockExtension],
  });
  await act(async () => root.render(createElement(EditorContent, { editor })));
}

async function insertDiagram() {
  const slash = "/diagram";
  await mountEditor(`<p>${slash}</p><p>Next paragraph</p>`);
  const command = getSlashCommandFilteredSections({ disabledExtensions: [], flaggedExtensions: [] })({
    query: slash.slice(1),
  })
    .flatMap(({ items }) => items)
    .find(({ key }) => key === "diagram");
  if (!command) throw new Error("Diagram slash command not found");
  await act(async () => command.command({ editor, range: { from: 1, to: 1 + slash.length } }));
  await act(async () => editor.view.focus());
}

const block = (index = 0) => container.querySelectorAll(".code-block")[index];

function toolbarButton(label: "Show code" | "Show diagram", index = 0) {
  const button = block(index)?.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);
  if (!button) throw new Error(`Missing ${label} button in block ${index}`);
  return button;
}

function visible(selector: string, index = 0) {
  const element = block(index)?.querySelector(selector);
  return element && !element.closest("[hidden], .hidden") ? element : null;
}

function expectSource(source: string, index = 0) {
  expect(visible("[data-node-view-content]", index)?.textContent).toBe(source);
  expect(toolbarButton("Show code", index).getAttribute("aria-pressed")).toBe("true");
}

async function typeText(text: string) {
  await act(async () => {
    editor.view.dispatch(editor.state.tr.insertText(text));
  });
}

async function finishRender() {
  await act(async () => {
    await vi.runOnlyPendingTimersAsync();
    await vi.dynamicImportSettled();
  });
}

async function leaveWithArrowDown() {
  await act(async () => {
    editor.view.dom.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
  });
  expect(editor.state.selection.$from.parent.type.name).toBe("paragraph");
}

async function click(button: HTMLButtonElement) {
  await act(async () => {
    button.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    // Happy DOM does not transfer focus when a button is clicked.
    button.focus();
  });
  await act(async () => button.click());
}

describe("Mermaid preview on block exit", () => {
  it("keeps a new empty diagram editable, including after leaving it", async () => {
    await insertDiagram();
    expectSource("");
    expect(visible("[data-mermaid-state]")).toBeNull();
    await leaveWithArrowDown();
    expectSource("");
    await act(async () => {
      editor.commands.setTextSelection(1);
    });
    await typeText(flowchart);
    await finishRender();
    expectSource(flowchart);
  });

  it.each(["ArrowDown", "an outside click"] as const)("previews the edited diagram after %s", async (exit) => {
    await insertDiagram();
    await typeText(flowchart);
    await finishRender();
    expectSource(flowchart);
    const saved = editor.getJSON();

    if (exit === "ArrowDown") {
      await leaveWithArrowDown();
    } else {
      const selection = editor.state.selection.from;
      expect(editor.isFocused).toBe(true);
      await click(outside);
      expect(editor.isFocused).toBe(false);
      expect(editor.state.selection.from).toBe(selection);
    }

    await finishRender();
    expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
    expect(visible("[data-node-view-content]")).toBeNull();
    expect(visible("svg text")?.textContent).toBe(flowchart);
    expect(editor.getJSON()).toEqual(saved);
  });

  it("previews the next edit after Show code without resetting another block", async () => {
    await mountEditor(`<p>Start</p>${diagramHTML}<p>Between</p>${diagramHTML}`);
    await finishRender();
    await click(toolbarButton("Show code", 1));
    await act(async () => {
      editor.view.focus();
      editor.commands.setTextSelection(editor.state.doc.child(0).nodeSize + 1 + flowchart.length);
    });
    expectSource(flowchart);
    await click(toolbarButton("Show diagram"));
    expect(visible("svg text")?.textContent).toBe(flowchart);
    await click(toolbarButton("Show code"));
    expectSource(flowchart);

    await act(async () => editor.view.focus());
    const extra = "\n  B --> C";
    await typeText(extra);
    expectSource(flowchart + extra);
    const saved = editor.getJSON();
    await leaveWithArrowDown();
    await finishRender();

    expect(visible("svg text")?.textContent).toBe(flowchart + extra);
    expect(editor.getJSON()).toEqual(saved);
    expectSource(flowchart, 1);
  });

  it("shows the invalid source and the parser error after leaving", async () => {
    await insertDiagram();
    const invalid = "flowchart TD\n  A -->";
    await typeText(invalid);
    await leaveWithArrowDown();
    await finishRender();

    expect(visible(".mermaid-diagram-error-message")?.textContent ?? "").toMatch(/parse error/i);
    expect(visible(".mermaid-diagram-source")?.textContent).toBe(invalid);
    expect(visible(".mermaid-diagram-canvas svg")).toBeNull();
  });

  it.each([true, false])("keeps ordinary code and the read-only preview intact (editable: %s)", async (editable) => {
    const code = "const value = 42;";
    await mountEditor(`<pre><code class="language-ts">${code}</code></pre><p>Next</p>${diagramHTML}`, editable);
    await finishRender();
    await act(async () => {
      editor.commands.setTextSelection(2);
    });
    expect(visible("[data-node-view-content]")?.textContent).toBe(code);
    expect(block()?.querySelector('[aria-label="Show diagram"]')).toBeNull();
    if (!editable) {
      await act(async () => {
        editor.commands.setTextSelection(editor.state.doc.content.size - 2);
      });
    }
    expect(visible("svg text", 1)?.textContent).toBe(flowchart);
  });
});
