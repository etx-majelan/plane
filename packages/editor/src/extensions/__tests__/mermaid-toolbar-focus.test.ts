/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Collaboration } from "@tiptap/extension-collaboration";
import { GapCursor } from "@tiptap/pm/gapcursor";
import { AllSelection, NodeSelection, TextSelection } from "@tiptap/pm/state";
import { Editor, EditorContent } from "@tiptap/react";
import { StarterKit } from "@tiptap/starter-kit";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import type { Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as Y from "yjs";
import { EditorContentWrapper } from "@/components/editors/editor-content";
import { CustomCalloutExtensionConfig } from "../callout/extension-config";
import { CustomCodeBlockExtension } from "../code";
import { CustomKeymap } from "../keymap";
import { UniqueID } from "../unique-id/extension";

// Happy DOM cannot lay out SVGs, but Mermaid can still parse the source.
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

let editor: Editor;
let container: HTMLDivElement;
let root: Root;
let outside: HTMLButtonElement;
let ydoc: Y.Doc | undefined;

beforeEach(() => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  container = document.createElement("div");
  outside = document.createElement("button");
  document.body.append(container, outside);
  root = createRoot(container);
});

async function mountEditor(content: string, { assignId = false, editable = true, withContentWrapper = false } = {}) {
  editor = new Editor({
    content: ydoc ? undefined : content,
    editable,
    extensions: [
      StarterKit.configure({ codeBlock: false, undoRedo: ydoc ? false : undefined }),
      CustomCalloutExtensionConfig,
      CustomCodeBlockExtension,
      CustomKeymap,
      ...(assignId ? [UniqueID.configure({ types: ["codeBlock"] })] : []),
      ...(ydoc ? [Collaboration.configure({ document: ydoc })] : []),
    ],
  });
  await act(async () => {
    root.render(
      withContentWrapper
        ? createElement(EditorContentWrapper, { editor, id: "diagram-editor" })
        : createElement(EditorContent, { editor })
    );
    if (ydoc) editor.commands.setContent(content);
  });
}

const emptyDiagram = '<pre><code class="language-mermaid"></code></pre><p>Next paragraph</p>';
const flowchart = "flowchart TD\n  A --> B";
const diagram = `<pre><code class="language-mermaid">${flowchart}</code></pre>`;
const macUserAgent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)";
const safariUserAgent = `${macUserAgent} AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15`;

afterEach(async () => {
  await act(async () => root.unmount());
  editor.destroy();
  ydoc?.destroy();
  ydoc = undefined;
  container.remove();
  outside.remove();
  vi.restoreAllMocks();
  vi.useRealTimers();
  Reflect.deleteProperty(globalThis, "IS_REACT_ACT_ENVIRONMENT");
});

function toolbarButton(label: string, index = 0) {
  const block = container.querySelectorAll(".code-block")[index];
  const button = block?.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);
  if (!button) throw new Error(`Missing ${label} button in block ${index}`);
  return button;
}

async function editDiagram(source: string) {
  await act(async () => {
    editor.view.focus();
    editor.view.dispatch(editor.state.tr.insertText(source));
  });
}

it("lets users copy and leave the toolbar after UniqueID assigns the block an ID", async () => {
  const source = "flowchart TD\n  A --> B";
  await mountEditor(emptyDiagram, { assignId: true });
  expect(editor.state.doc.firstChild?.attrs.id).toBeNull();
  const originalCopy = toolbarButton("Copy code");
  await editDiagram(source);
  expect(editor.state.doc.firstChild?.attrs.id).toEqual(expect.any(String));
  const saved = editor.getJSON();
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  const copy = toolbarButton("Copy code");
  const showCode = toolbarButton("Show code");
  expect(copy).not.toBe(originalCopy);

  await act(async () => copy.focus());
  expect(editor.isFocused).toBe(false);
  expect(copy.isConnected).toBe(true);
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

it("copies the source when Safari does not focus the button on click", async () => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(safariUserAgent);
  const source = "flowchart TD\n  A --> B";
  await mountEditor(emptyDiagram);
  await editDiagram(source);
  const saved = editor.getJSON();
  const copy = toolbarButton("Copy code");
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);

  await act(async () => {
    // Safari blurs the editor on an uncanceled mousedown without focusing the button.
    if (copy.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }))) editor.view.dom.blur();
  });
  await act(async () => copy.click());
  expect(writeText).toHaveBeenCalledWith(source);
  expect(document.activeElement).not.toBe(copy);
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");

  await act(async () => outside.focus());
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
  expect(editor.getJSON()).toEqual(saved);
});

it.each([
  {
    browser: "Chrome",
    userAgent: `${macUserAgent} AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36`,
    focusOnClick: true,
  },
  {
    browser: "Safari when no preview switch is pending",
    userAgent: safariUserAgent,
    focusOnClick: false,
  },
])("does not cancel a Copy code press in $browser", async ({ userAgent, focusOnClick }) => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(userAgent);
  await mountEditor(focusOnClick ? emptyDiagram : `<p>Before</p>${diagram}`);
  if (focusOnClick) await editDiagram(flowchart);
  const showCode = toolbarButton("Show code");
  await act(async () => {
    showCode.focus();
    showCode.click();
  });

  const copy = toolbarButton("Copy code");
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  const press = new MouseEvent("mousedown", { bubbles: true, cancelable: true });
  await act(async () => {
    if (!copy.dispatchEvent(press)) return;
    if (focusOnClick) copy.focus();
    else showCode.blur();
  });
  expect(press.defaultPrevented).toBe(false);
  if (focusOnClick) expect(document.activeElement).toBe(copy);
  await act(async () => copy.click());
  expect(writeText).toHaveBeenCalledWith(flowchart);
});

it("previews the edited diagram when a divider click keeps focus in the editor", async () => {
  await mountEditor('<pre><code class="language-mermaid"></code></pre><hr>');
  await editDiagram(flowchart);
  const dividerPos = editor.state.doc.child(0).nodeSize;
  const divider = container.querySelector("hr");
  if (!divider) throw new Error("Missing divider");
  // Happy DOM has no layout, so supply the divider's hit-test position.
  vi.spyOn(editor.view, "posAtCoords").mockReturnValue({ pos: dividerPos, inside: dividerPos });

  await act(async () => {
    divider.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    divider.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
  });
  const { selection } = editor.state;
  expect(selection).toBeInstanceOf(NodeSelection);
  expect(selection.from).toBe(dividerPos);
  expect(editor.isFocused).toBe(true);
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it("previews the edited diagram when the gap cursor moves between dividers", async () => {
  await mountEditor('<pre><code class="language-mermaid"></code></pre><hr><hr>');
  await editDiagram(flowchart);
  const { doc } = editor.state;
  const gap = doc.child(0).nodeSize + doc.child(1).nodeSize;
  const { view } = editor;
  vi.spyOn(view, "posAtCoords").mockReturnValue({ pos: gap, inside: -1 });

  await act(async () => {
    view.dom.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    view.dom.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
  });
  expect(editor.state.selection).toBeInstanceOf(GapCursor);
  expect(editor.state.selection.from).toBe(gap);
  expect(editor.isFocused).toBe(true);
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it.each(["editor", "first toolbar"])(
  "lets the next toolbar finish a click from the %s before previewing",
  async (from) => {
    const nextSource = "const value = 42;";
    await mountEditor(`${emptyDiagram}<pre><code class="language-ts">${nextSource}</code></pre>`);
    await editDiagram(flowchart);
    if (from === "first toolbar") await act(async () => toolbarButton("Copy code").focus());
    const nextCopy = toolbarButton("Copy code", 1);
    const showCode = toolbarButton("Show code");
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    const pointer = { bubbles: true, pointerId: 1, isPrimary: true };

    await act(async () => {
      nextCopy.dispatchEvent(new PointerEvent("pointerdown", pointer));
      nextCopy.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
      nextCopy.focus();
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(document.activeElement).toBe(nextCopy);
    expect(showCode.getAttribute("aria-pressed")).toBe("true");

    await act(async () => {
      nextCopy.dispatchEvent(new PointerEvent("pointerup", pointer));
      nextCopy.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    });
    expect(showCode.getAttribute("aria-pressed")).toBe("true");
    await act(async () => nextCopy.click());
    expect(writeText).toHaveBeenCalledWith(nextSource);
    await act(async () => vi.advanceTimersByTimeAsync(0));
    expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
  }
);

it("keeps edited source visible if the editor wrapper restores focus during the next toolbar press", async () => {
  const nextSource = "const value = 42;";
  await mountEditor(`${emptyDiagram}<pre><code class="language-ts">${nextSource}</code></pre>`, {
    withContentWrapper: true,
  });
  await editDiagram(flowchart);
  const caret = editor.state.selection.from;
  const nextCopy = toolbarButton("Copy code", 1);
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };

  await act(async () => {
    nextCopy.dispatchEvent(new PointerEvent("pointerdown", pointer));
    nextCopy.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    nextCopy.focus();
    expect(editor.isFocused).toBe(false);
  });
  await act(async () => vi.advanceTimersByTimeAsync(50));
  expect(editor.isFocused).toBe(true);
  expect(document.activeElement).toBe(editor.view.dom);
  expect(editor.state.selection.from).toBe(caret);

  await act(async () => {
    nextCopy.dispatchEvent(new PointerEvent("pointerup", pointer));
    nextCopy.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    nextCopy.click();
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(writeText).toHaveBeenCalledWith(nextSource);
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");
  expect(container.querySelector(".code-block [data-node-view-content]")?.textContent).toBe(flowchart);

  await act(async () => outside.focus());
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it.each([false, true])("restores source after a long toolbar press unless Diagram was chosen: %s", async (manual) => {
  const nextSource = "const value = 42;";
  await mountEditor(`${emptyDiagram}<pre><code class="language-ts">${nextSource}</code></pre>`, {
    withContentWrapper: true,
  });
  await editDiagram(flowchart);
  const caret = editor.state.selection.from;
  if (manual) await act(async () => toolbarButton("Show diagram").click());
  await act(async () => outside.focus());
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");

  const nextCopy = toolbarButton("Copy code", 1);
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };
  await act(async () => {
    nextCopy.dispatchEvent(new PointerEvent("pointerdown", pointer));
    nextCopy.focus();
    await vi.advanceTimersByTimeAsync(50);
  });
  expect(document.activeElement).toBe(editor.view.dom);
  expect(editor.state.selection.from).toBe(caret);
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");

  await act(async () => {
    nextCopy.dispatchEvent(new PointerEvent("pointerup", pointer));
    nextCopy.click();
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(writeText).toHaveBeenCalledWith(nextSource);
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe(String(!manual));
  const source = container.querySelector(".code-block [data-node-view-content]");
  expect(source?.textContent).toBe(flowchart);
  expect(Boolean(source?.closest(".hidden"))).toBe(manual);
});

it.each(["caret", "text selection"])("keeps Diagram open after restoring the same %s", async (kind) => {
  await mountEditor(emptyDiagram, { withContentWrapper: true });
  await editDiagram(flowchart);
  const caret = editor.state.selection.from;
  if (kind === "text selection") {
    await act(async () => editor.commands.setTextSelection({ from: caret - 4, to: caret - 2 }));
  }
  const savedSelection = editor.state.selection;
  const showDiagram = toolbarButton("Show diagram");
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };

  await act(async () => {
    showDiagram.dispatchEvent(new PointerEvent("pointerdown", pointer));
    showDiagram.focus();
    showDiagram.dispatchEvent(new PointerEvent("pointerup", pointer));
    showDiagram.click();
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(editor.isFocused).toBe(false);
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");

  await act(async () => vi.advanceTimersByTimeAsync(50));
  expect(document.activeElement).toBe(editor.view.dom);
  expect(editor.state.selection.eq(savedSelection)).toBe(true);
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");

  await act(async () => {
    if (kind === "text selection") {
      editor.commands.setTextSelection({ from: savedSelection.from, to: savedSelection.to + 1 });
    } else {
      editor.commands.setTextSelection(caret - 1);
    }
  });
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");
  expect(container.querySelector("[data-node-view-content]")?.closest(".hidden")).toBeNull();
});

it("reveals selected Mermaid text when Mod-A follows a restored preview caret", async () => {
  await mountEditor(`${emptyDiagram}${diagram}`, { withContentWrapper: true });
  await editDiagram(flowchart);
  const caret = editor.state.selection.from;
  const showDiagram = toolbarButton("Show diagram");
  await act(async () => {
    showDiagram.focus();
    showDiagram.click();
  });
  await act(async () => vi.advanceTimersByTimeAsync(50));
  expect(document.activeElement).toBe(editor.view.dom);
  expect(editor.state.selection.from).toBe(caret);
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");

  const mac = /Mac|iP(hone|[oa]d)/.test(navigator.platform);
  const selectAll = async () => {
    await act(async () => {
      editor.view.dom.dispatchEvent(
        new KeyboardEvent("keydown", { key: "a", bubbles: true, metaKey: mac, ctrlKey: !mac })
      );
    });
  };
  await selectAll();
  expect(editor.state.selection).toBeInstanceOf(TextSelection);
  expect(editor.state.selection.from).toBe(1);
  expect(editor.state.selection.to).toBe(flowchart.length + 1);
  const source = container.querySelector("[data-node-view-content]");
  expect(source?.textContent).toBe(flowchart);
  expect(source?.closest(".hidden")).toBeNull();
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");

  await selectAll();
  expect(editor.state.selection).toBeInstanceOf(AllSelection);
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");
  expect(toolbarButton("Show diagram", 1).getAttribute("aria-pressed")).toBe("true");
});

it("previews on keyboard exit after a window blur interrupts a pointer press", async () => {
  await mountEditor(emptyDiagram);
  await editDiagram(flowchart);
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };

  await act(async () => {
    editor.view.dom.dispatchEvent(new PointerEvent("pointerdown", pointer));
    window.dispatchEvent(new FocusEvent("blur"));
    window.dispatchEvent(new FocusEvent("focus"));
  });
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");

  await act(async () => {
    editor.view.dom.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
  });
  expect(editor.state.selection.$head.parent.type.name).toBe("paragraph");
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it("previews when a pointer selects the callout enclosing the edited Mermaid block", async () => {
  await mountEditor(`<div data-block-type="callout-component">${emptyDiagram}</div>`);
  await act(async () => editor.commands.setTextSelection(2));
  await editDiagram(flowchart);
  const callout = container.querySelector('[data-block-type="callout-component"]');
  if (!callout) throw new Error("Missing callout");
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };

  await act(async () => {
    callout.dispatchEvent(new PointerEvent("pointerdown", pointer));
    editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, 0)));
  });
  expect(editor.isFocused).toBe(true);
  expect(editor.state.selection).toBeInstanceOf(NodeSelection);
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");

  await act(async () => {
    callout.dispatchEvent(new PointerEvent("pointerup", pointer));
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it("keeps edited source visible when a drag starts outside and ends in the source", async () => {
  await mountEditor(emptyDiagram);
  await editDiagram(flowchart);
  const paragraph = container.querySelector("p");
  const source = container.querySelector("[data-node-view-content]");
  if (!paragraph || !source) throw new Error("Missing Mermaid source or next paragraph");
  const { doc } = editor.state;
  const next = doc.child(0).nodeSize + 1;
  const selection = TextSelection.create(doc, next, 2);
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };

  // Happy DOM has no layout; dispatch the caret and range that the press and drag would place.
  await act(async () => {
    paragraph.dispatchEvent(new PointerEvent("pointerdown", pointer));
    editor.commands.setTextSelection(next);
    await vi.advanceTimersByTimeAsync(50);
  });
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");
  await act(async () => {
    source.dispatchEvent(new PointerEvent("pointermove", pointer));
    editor.view.dispatch(editor.state.tr.setSelection(selection));
    source.dispatchEvent(new PointerEvent("pointerup", pointer));
    await vi.advanceTimersByTimeAsync(0);
  });

  expect(editor.state.selection.eq(selection)).toBe(true);
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");
  await act(async () => editor.commands.setTextSelection(next));
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it("does not reopen the old source when a click focuses the next paragraph", async () => {
  await mountEditor(emptyDiagram);
  await editDiagram(flowchart);
  const savedCaret = editor.state.selection.from;
  await act(async () => outside.focus());
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");

  const paragraph = container.querySelector("p");
  if (!paragraph) throw new Error("Missing next paragraph");
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };
  await act(async () => {
    paragraph.dispatchEvent(new PointerEvent("pointerdown", pointer));
    editor.view.focus();
  });
  expect(editor.state.selection.from).toBe(savedCaret);
  expect(editor.isFocused).toBe(true);
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");

  const next = editor.state.doc.child(0).nodeSize + 1;
  await act(async () => {
    editor.commands.setTextSelection(next);
    paragraph.dispatchEvent(new PointerEvent("pointerup", pointer));
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(editor.state.selection.$head.parent.type.name).toBe("paragraph");
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it("previews a Mermaid edit that leaves the caret in place", async () => {
  const source = `${flowchart}[Ready]`;
  await mountEditor(emptyDiagram);
  await editDiagram(source);
  const caret = source.indexOf("Ready") + 1;
  await act(async () => editor.commands.setTextSelection(caret));
  await act(async () => outside.focus());
  const showDiagram = toolbarButton("Show diagram");
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");

  const showCode = toolbarButton("Show code");
  await act(async () => {
    showCode.focus();
    showCode.click();
  });
  const content = container.querySelector("[data-node-view-content]");
  if (!content) throw new Error("Missing Mermaid source");
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };
  await act(async () => {
    content.dispatchEvent(new PointerEvent("pointerdown", pointer));
    editor.view.focus();
    content.dispatchEvent(new PointerEvent("pointerup", pointer));
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(editor.isFocused).toBe(true);
  expect(editor.state.selection.from).toBe(caret);

  // Apply the same transaction as Delete; Happy DOM has no native text editing.
  await act(async () => editor.view.dispatch(editor.state.tr.delete(caret, caret + 1)));
  expect(editor.state.selection.from).toBe(caret);
  expect(editor.state.doc.firstChild?.textContent).toBe(`${flowchart}[eady]`);
  expect(showCode.getAttribute("aria-pressed")).toBe("true");
  const saved = editor.getJSON();

  await act(async () => outside.focus());
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");
  expect(editor.getJSON()).toEqual(saved);
});

it("keeps Show code selected when its click blurs the editor without focusing the button", async () => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(safariUserAgent);
  await mountEditor(emptyDiagram);
  await editDiagram(flowchart);
  const showCode = toolbarButton("Show code");
  const pointer = { bubbles: true, pointerId: 1, isPrimary: true };
  await act(async () => {
    showCode.dispatchEvent(new PointerEvent("pointerdown", pointer));
    if (showCode.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }))) {
      editor.view.dom.blur();
    }
  });
  expect(editor.isFocused).toBe(false);
  expect(document.activeElement).not.toBe(showCode);

  await act(async () => {
    showCode.dispatchEvent(new PointerEvent("pointerup", pointer));
    showCode.click();
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(showCode.getAttribute("aria-pressed")).toBe("true");
});

it.each(["Show code", "Show diagram"])("keeps %s selected while dragging through a diagram", async (view) => {
  await mountEditor(`<p>Before</p>${diagram}<p>After</p>`);
  const button = toolbarButton(view);
  await act(async () => {
    button.click();
    editor.view.focus();
  });
  const { doc } = editor.state;
  const inside = doc.child(0).nodeSize + 2;
  const after = doc.content.size - 2;

  const dragTo = async (head: number) => {
    await act(async () => editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(doc, 1, head))));
    expect(button.getAttribute("aria-pressed")).toBe("true");
  };
  await dragTo(inside);
  await dragTo(after);
  await dragTo(2);
  await act(async () => editor.commands.setTextSelection(after));
  expect(button.getAttribute("aria-pressed")).toBe("true");
});

it("keeps each diagram's view during a selection across multiple diagrams", async () => {
  await mountEditor(`<p>Before</p>${diagram}${diagram}<p>After</p>`);
  const preview = toolbarButton("Show diagram");
  const source = toolbarButton("Show code", 1);
  await act(async () => {
    source.click();
    editor.view.focus();
  });

  await act(async () => {
    const { doc } = editor.state;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(doc, 1, doc.content.size - 1)));
  });
  expect(preview.getAttribute("aria-pressed")).toBe("true");
  expect(source.getAttribute("aria-pressed")).toBe("true");

  await act(async () => editor.commands.setTextSelection(2));
  expect(preview.getAttribute("aria-pressed")).toBe("true");
  expect(source.getAttribute("aria-pressed")).toBe("true");
});

it.each(["the whole document", "a whole node"] as const)("keeps each block's view when selecting %s", async (scope) => {
  await mountEditor(`<p>Before</p>${diagram}${diagram}<p>After</p>`);
  const { doc } = editor.state;
  const preview = toolbarButton("Show diagram");
  const source = toolbarButton("Show code", 1);
  await act(async () => source.click());
  await act(async () => editor.view.focus());

  await act(async () => {
    if (scope === "the whole document") {
      editor.commands.selectAll();
    } else {
      editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(doc, doc.child(0).nodeSize)));
    }
  });
  expect(editor.state.selection).toBeInstanceOf(scope === "the whole document" ? AllSelection : NodeSelection);
  expect(preview.getAttribute("aria-pressed")).toBe("true");
  expect(source.getAttribute("aria-pressed")).toBe("true");

  await act(async () => {
    editor.commands.setTextSelection(1);
  });
  expect(preview.getAttribute("aria-pressed")).toBe("true");
  expect(source.getAttribute("aria-pressed")).toBe("true");
});

it("keeps the source visible when the selection extends backward into the previous paragraph", async () => {
  const source = "flowchart TD\n  A --> B";
  await mountEditor(`<p>Previous</p>${emptyDiagram}`);
  const start = editor.state.doc.child(0).nodeSize + 1;
  await act(async () => {
    editor.commands.setTextSelection(start);
  });
  await editDiagram(source);

  await act(async () => {
    const { doc, selection } = editor.state;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(doc, selection.anchor, 1)));
  });
  expect(editor.state.selection.$from.parent.type.name).toBe("paragraph");
  expect(editor.state.selection.$to.parent.type.name).toBe("codeBlock");
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");

  await act(async () => {
    editor.commands.setTextSelection(1);
  });
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it("previews when the first selection after editing is a range in the next paragraph", async () => {
  await mountEditor(emptyDiagram);
  await editDiagram(flowchart);
  expect(editor.state.selection.$head.parent.type.name).toBe("codeBlock");
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");

  const { doc } = editor.state;
  const next = doc.child(0).nodeSize + 1;
  await act(async () => editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(doc, next, next + 4))));
  const { from, to } = editor.state.selection;
  expect(doc.textBetween(from, to)).toBe("Next");
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

it("keeps the preview open when a remote insert moves the unfocused selection", async () => {
  const source = "flowchart TD\n  A --> B";
  const sharedDoc = new Y.Doc();
  ydoc = sharedDoc;
  await mountEditor(emptyDiagram);
  await act(async () => {
    editor.commands.setTextSelection(1);
  });
  await editDiagram(source);
  const selection = editor.state.selection.from;

  await act(async () => outside.focus());
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
  await act(async () => {
    sharedDoc.transact(() => sharedDoc.getXmlFragment("default").insert(0, [new Y.XmlElement("paragraph")]), "remote");
  });

  expect(editor.isFocused).toBe(false);
  expect(editor.state.selection.from).toBeGreaterThan(selection);
  expect(editor.state.selection.$from.parent.type.name).toBe("codeBlock");
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
});

async function pauseNextRender() {
  const { default: mermaid } = await import("mermaid");
  const render = mermaid.render;
  let resume!: () => void;
  const pending = new Promise<void>((resolve) => {
    resume = resolve;
  });
  const renderNext = vi.spyOn(mermaid, "render").mockImplementationOnce(async (id, source) => {
    await pending;
    return render(id, source);
  });
  return {
    renderNext,
    finishRender: async () => {
      resume();
      await renderNext.mock.results[0].value;
    },
  };
}

function sharedDiagramSource(doc: Y.Doc) {
  const block = doc.getXmlFragment("default").get(0);
  const source = block instanceof Y.XmlElement ? block.get(0) : undefined;
  if (!(source instanceof Y.XmlText)) throw new Error("Missing collaborative Mermaid source");
  return source;
}

it("keeps Diagram open when a collaborator shifts the restored caret", async () => {
  const sharedDoc = new Y.Doc();
  ydoc = sharedDoc;
  // Default attributes let y-tiptap keep the shifted text position instead of matching the block by its language.
  await mountEditor("<pre><code></code></pre><p>Next paragraph</p>", { withContentWrapper: true });
  await act(async () => editor.commands.setTextSelection(1));
  await editDiagram(flowchart);
  const caret = flowchart.indexOf("A -->") + 1;
  await act(async () => editor.commands.setTextSelection(caret));
  const showDiagram = toolbarButton("Show diagram");
  await act(async () => {
    showDiagram.focus();
    showDiagram.click();
    await vi.advanceTimersByTimeAsync(50);
  });
  expect(document.activeElement).toBe(editor.view.dom);
  expect(editor.state.selection.from).toBe(caret);
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");

  const indent = "  ";
  const lineStart = flowchart.indexOf("\n") + 1;
  await act(async () => sharedDoc.transact(() => sharedDiagramSource(sharedDoc).insert(lineStart, indent), "remote"));
  expect(editor.isFocused).toBe(true);
  expect(editor.state.selection.from).toBe(caret + indent.length);
  expect(editor.state.selection.$head.parent.textContent).toBe(flowchart.replace("\n", "\n" + indent));
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");

  await act(async () => outside.focus());
  await act(async () => editor.view.focus());
  expect(showDiagram.getAttribute("aria-pressed")).toBe("true");
  await act(async () => editor.commands.setTextSelection(caret + indent.length - 1));
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");
});

it("shows empty source when a collaborator clears an automatically opened diagram", async () => {
  const sharedDoc = new Y.Doc();
  ydoc = sharedDoc;
  await mountEditor(emptyDiagram);
  await act(async () => editor.commands.setTextSelection(1));
  await editDiagram(flowchart);
  await act(async () => outside.focus());
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");

  const source = sharedDiagramSource(sharedDoc);
  await act(async () => sharedDoc.transact(() => source.delete(0, source.length), "remote"));

  expect(editor.state.doc.firstChild?.type.name).toBe("codeBlock");
  expect(editor.state.doc.firstChild?.textContent).toBe("");
  expect(container.querySelector("[data-node-view-content]")?.closest(".hidden")).toBeNull();
  expect(toolbarButton("Show code").getAttribute("aria-pressed")).toBe("true");
});

it("keeps the read-only preview and scroll position during a collaborator's edit", async () => {
  const sharedDoc = new Y.Doc();
  ydoc = sharedDoc;
  const ready = `${flowchart}[Ready]`;
  const done = `${flowchart}[Done]`;
  const initialRender = await pauseNextRender();
  await mountEditor(`<pre><code class="language-mermaid">${ready}</code></pre>`, { editable: false });
  await act(async () => {
    await vi.runOnlyPendingTimersAsync();
    await vi.dynamicImportSettled();
  });
  expect(initialRender.renderNext).toHaveBeenCalledWith(expect.any(String), ready);
  await act(initialRender.finishRender);
  initialRender.renderNext.mockRestore();

  const preview = container.querySelector<HTMLDivElement>('.mermaid-diagram[data-mermaid-state="rendered"]');
  if (!preview) throw new Error("Missing initial read-only preview");
  const svgText = () => preview.querySelector(".mermaid-diagram-canvas svg text");
  expect(svgText()?.textContent).toBe(ready);
  preview.scrollLeft = 48;

  const { renderNext, finishRender } = await pauseNextRender();
  const source = sharedDiagramSource(sharedDoc);
  const labelStart = ready.indexOf("Ready");
  await act(async () => {
    sharedDoc.transact(() => {
      source.delete(labelStart, "Ready".length);
      source.insert(labelStart, "Done");
    }, "remote");
  });
  expect(editor.state.doc.firstChild?.textContent).toBe(done);
  const expectPendingPreview = () => {
    expect(container.querySelector(".mermaid-diagram")).toBe(preview);
    expect(preview.scrollLeft).toBe(48);
    expect(svgText()?.textContent).toBe(ready);
    expect(preview.querySelector(".mermaid-diagram-canvas")?.hasAttribute("hidden")).toBe(false);
    expect(preview.querySelector(".mermaid-diagram-loading")?.textContent).toBe("Rendering diagram…");
  };
  expectPendingPreview();

  await act(async () => vi.runOnlyPendingTimersAsync());
  expect(renderNext).toHaveBeenCalledWith(expect.any(String), done);
  expectPendingPreview();

  await act(finishRender);
  expect(container.querySelector(".mermaid-diagram")).toBe(preview);
  expect(preview.scrollLeft).toBe(48);
  expect(svgText()?.textContent).toBe(done);
  expect(preview.querySelector(".mermaid-diagram-loading")).toBeNull();
});

it.each([true, false])("keeps the accessible Diagram and Code icons (editable: %s)", async (editable) => {
  await mountEditor(diagram, { editable });

  for (const label of ["Show diagram", "Show code"]) {
    const button = toolbarButton(label);
    expect(button.querySelector("svg")).not.toBeNull();
    expect(button.textContent?.trim()).toBe("");
  }
});

it("shows loading instead of the old diagram when leaving before the new render finishes", async () => {
  const ready = `${flowchart}[Ready]`;
  const done = `${flowchart}[Done]`;
  await mountEditor(`<pre><code class="language-mermaid">${ready}</code></pre><p>Next paragraph</p>`);
  const svgText = () => container.querySelector(".mermaid-diagram-canvas:not([hidden]) svg text");
  const initialSvgText = await vi.waitUntil(async () => {
    await act(async () => {
      await vi.runOnlyPendingTimersAsync();
      await vi.dynamicImportSettled();
    });
    return svgText();
  });
  expect(initialSvgText.textContent).toBe(ready);

  const { renderNext, finishRender } = await pauseNextRender();
  await act(async () => toolbarButton("Show code").click());
  await act(async () => {
    editor.view.focus();
    const labelStart = ready.indexOf("Ready") + 1;
    editor.view.dispatch(editor.state.tr.insertText("Done", labelStart, labelStart + "Ready".length));
    editor.commands.setTextSelection(done.length + 1);
  });
  const saved = editor.getJSON();
  await act(async () => {
    editor.view.dom.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
  });
  expect(editor.state.selection.$head.parent.type.name).toBe("paragraph");
  expect(toolbarButton("Show diagram").getAttribute("aria-pressed")).toBe("true");
  expect(container.querySelector(".mermaid-diagram-loading")?.closest("[hidden]")).toBeNull();
  expect(svgText()).toBeNull();

  await act(async () => vi.runOnlyPendingTimersAsync());
  expect(renderNext).toHaveBeenCalledWith(expect.any(String), done);
  expect(container.querySelector(".mermaid-diagram-loading")?.closest("[hidden]")).toBeNull();
  expect(svgText()).toBeNull();

  await act(finishRender);
  expect(container.querySelector(".mermaid-diagram-loading")).toBeNull();
  expect(svgText()?.textContent).toBe(done);
  expect(editor.getJSON()).toEqual(saved);
});

it("shows invalid source and a parse error without a visible diagram SVG", async () => {
  const source = "flowchart TD\n  A -->";
  await mountEditor(emptyDiagram);
  await editDiagram(source);
  await act(async () => outside.focus());
  const preview = await vi.waitUntil(async () => {
    await act(async () => {
      await vi.runOnlyPendingTimersAsync();
      await vi.dynamicImportSettled();
    });
    return container.querySelector('.mermaid-diagram[data-mermaid-state="error"]');
  });
  expect(preview.closest("[hidden]")).toBeNull();
  expect(preview.querySelector(".mermaid-diagram-error-message")?.textContent).toMatch(/parse error/i);
  expect(preview.querySelector(".mermaid-diagram-source")?.textContent).toBe(source);
  const svg = preview.querySelector(".mermaid-diagram-canvas svg");
  expect(svg && !svg.closest("[hidden], .hidden") ? svg : null).toBeNull();
});
