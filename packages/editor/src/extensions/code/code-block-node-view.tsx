/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { GapCursor } from "@tiptap/pm/gapcursor";
import type { Node as ProseMirrorNode } from "@tiptap/pm/model";
import { NodeSelection, TextSelection } from "@tiptap/pm/state";
import type { Selection } from "@tiptap/pm/state";
import type { Editor, EditorEvents } from "@tiptap/core";
import { isChangeOrigin } from "@tiptap/extension-collaboration";
import { NodeViewWrapper, NodeViewContent } from "@tiptap/react";
import ts from "highlight.js/lib/languages/typescript";
import { common, createLowlight } from "lowlight";
import { CodeOutline, CopyOutline, TickOutline, WorkflowsOutline } from "@makeplane/propel/icons";
import { useEffect, useRef, useState } from "react";
// ui
import { IconButton } from "@makeplane/propel/components/icon-button";
// plane utils
import { cn, isMermaidLanguage, isMermaidSource } from "@plane/utils";
// types
import type { TCodeBlockAttributes } from "./types";
import { ECodeBlockAttributeNames } from "./types";
// components
import { MermaidDiagram } from "./mermaid-diagram";

// we just have ts support for now
const lowlight = createLowlight(common);
lowlight.register("ts", ts);

type Props = {
  node: ProseMirrorNode;
  editor: Editor;
  getPos: () => number | undefined;
};

function getSourceSelection(selection: Selection, pos: number | undefined) {
  if (
    pos !== undefined &&
    selection instanceof TextSelection &&
    selection.$anchor.start() === pos + 1 &&
    selection.$head.start() === pos + 1
  ) {
    return { anchor: selection.$anchor.parentOffset, head: selection.$head.parentOffset };
  }
  return undefined;
}

export function CodeBlockComponent({ node, editor, getPos }: Props) {
  const [copied, setCopied] = useState(false);
  // derived values
  const attrs = node.attrs as TCodeBlockAttributes;
  const language = attrs[ECodeBlockAttributeNames.LANGUAGE];
  // a block with no language still renders when its source starts like a Mermaid diagram
  const isMermaid = isMermaidLanguage(language) || (!language && isMermaidSource(node.textContent));
  const isEmpty = !node.textContent.trim();
  const [showMermaidCode, setShowMermaidCode] = useState(() => isEmpty);
  const showCode = !isMermaid || showMermaidCode || (editor.isEditable && isEmpty);

  const toolbarRef = useRef<HTMLDivElement>(null);
  const wasInside = useRef(false);
  const pendingExit = useRef(false);
  const previewSelection = useRef<ReturnType<typeof getSourceSelection>>(undefined);
  useEffect(() => {
    if (!isMermaid || !editor.isEditable) return;

    const editorElement = editor.view.dom;
    const ownerDocument = editorElement.ownerDocument;
    let pressedPointer: number | undefined;
    let releaseTimer: ReturnType<typeof setTimeout> | undefined;
    const selectionTouchesBlock = (pos = getPos()) => {
      if (pos === undefined) return false;
      const { doc, selection } = editor.state;
      if (selection instanceof NodeSelection) return selection.from === pos;
      const block = doc.nodeAt(pos);
      return !!block && selection.from <= pos + block.nodeSize - 1 && selection.to >= pos + 1;
    };
    const leaveBlock = () => {
      if (!wasInside.current) return;
      if (pressedPointer !== undefined) {
        pendingExit.current = true;
        return;
      }
      pendingExit.current = false;
      wasInside.current = false;
      const pos = getPos();
      if (pos !== undefined && editor.state.doc.nodeAt(pos)?.textContent.trim()) setShowMermaidCode(false);
    };
    const onPointerDown = ({ button, isPrimary, pointerId, target }: PointerEvent) => {
      if (button !== 0 || !isPrimary) return;
      if (!wasInside.current && !(target instanceof Node && editorElement.contains(target))) return;
      clearTimeout(releaseTimer);
      pressedPointer = pointerId;
    };
    const syncSelection = () => {
      // Background edits can move a saved cursor without the user returning to the editor.
      if (!editor.isFocused) return;
      const pos = getPos();
      if (pos === undefined) return;
      const { selection } = editor.state;
      const sourceSelection = getSourceSelection(selection, pos);
      const savedSelection = previewSelection.current;
      // The wrapper may restore the same selection after the Diagram click has finished.
      if (
        sourceSelection &&
        savedSelection &&
        sourceSelection.anchor === savedSelection.anchor &&
        sourceSelection.head === savedSelection.head
      ) {
        return;
      }
      previewSelection.current = undefined;
      if (selection instanceof GapCursor || (selection instanceof NodeSelection && selection.from !== pos)) {
        leaveBlock();
        return;
      }
      if (sourceSelection) {
        pendingExit.current = false;
        wasInside.current = true;
        setShowMermaidCode(true);
      } else if (selection instanceof TextSelection && !selectionTouchesBlock(pos)) {
        leaveBlock();
      } else if (pendingExit.current && selectionTouchesBlock(pos)) {
        // A drag may select the source after its initial caret move queued an exit.
        pendingExit.current = false;
      }
    };
    const finishPointer = () => {
      clearTimeout(releaseTimer);
      if (pressedPointer === undefined) return;
      pressedPointer = undefined;
      // The wrapper can restore focus without emitting selectionUpdate or queuing an exit.
      if (editor.isFocused) syncSelection();
      else if (pendingExit.current) leaveBlock();
    };
    const onPointerEnd = ({ pointerId }: PointerEvent) => {
      if (pressedPointer !== pointerId) return;
      // Keep the layout stable through mouseup and click so the pressed control still receives its click.
      releaseTimer = setTimeout(finishPointer);
    };
    const isInToolbar = (target: EventTarget | null) => target instanceof Node && toolbarRef.current?.contains(target);
    const onSelectionUpdate = ({ transaction }: EditorEvents["selectionUpdate"]) => {
      if (!isChangeOrigin(transaction)) syncSelection();
    };
    const onUpdate = ({ transaction }: EditorEvents["update"]) => {
      if (isChangeOrigin(transaction)) {
        // Rebase the explicit preview choice on the caret or range that Yjs restored.
        if (previewSelection.current) previewSelection.current = getSourceSelection(editor.state.selection, getPos());
        return;
      }
      if (!editor.isFocused || !transaction.docChanged) return;
      const pos = getPos();
      const { selection } = transaction;
      if (pos === undefined || !(selection instanceof TextSelection) || selection.$head.start() !== pos + 1) return;
      // Delete can edit the source without moving the caret or emitting selectionUpdate.
      const previous = transaction.before.nodeAt(transaction.mapping.invert().map(pos));
      if (previous?.textContent === selection.$head.parent.textContent) return;
      if (previewSelection.current !== undefined) {
        previewSelection.current = undefined;
        setShowMermaidCode(true);
      }
      pendingExit.current = false;
      wasInside.current = true;
    };
    const onFocus = () => {
      // A click can focus the editor before placing its caret; let selectionUpdate use the new position.
      if (pressedPointer === undefined) syncSelection();
    };
    const onFocusExit = ({ relatedTarget }: FocusEvent) => {
      // Keep the source open while focus moves between the editor and its toolbar so Copy code can receive the click.
      if (relatedTarget === editorElement || isInToolbar(relatedTarget)) return;
      leaveBlock();
    };
    const onBlur = ({ event }: EditorEvents["blur"]) => onFocusExit(event);
    const onToolbarFocusOut = (event: FocusEvent) => {
      if (isInToolbar(event.target)) onFocusExit(event);
    };

    syncSelection();
    editor.on("selectionUpdate", onSelectionUpdate);
    editor.on("update", onUpdate);
    editor.on("focus", onFocus);
    editor.on("blur", onBlur);
    // The editor outlives the keyed toolbar, which UniqueID can replace.
    editorElement.addEventListener("focusout", onToolbarFocusOut);
    ownerDocument.addEventListener("pointerdown", onPointerDown, true);
    ownerDocument.addEventListener("pointerup", onPointerEnd, true);
    ownerDocument.addEventListener("pointercancel", onPointerEnd, true);
    // When the window loses focus it can miss the matching pointerup.
    ownerDocument.defaultView?.addEventListener("blur", finishPointer);
    return () => {
      wasInside.current = false;
      pendingExit.current = false;
      previewSelection.current = undefined;
      editor.off("selectionUpdate", onSelectionUpdate);
      editor.off("update", onUpdate);
      editor.off("focus", onFocus);
      editor.off("blur", onBlur);
      editorElement.removeEventListener("focusout", onToolbarFocusOut);
      ownerDocument.removeEventListener("pointerdown", onPointerDown, true);
      ownerDocument.removeEventListener("pointerup", onPointerEnd, true);
      ownerDocument.removeEventListener("pointercancel", onPointerEnd, true);
      ownerDocument.defaultView?.removeEventListener("blur", finishPointer);
      clearTimeout(releaseTimer);
    };
  }, [editor, getPos, isMermaid]);

  const copyToClipboard = async (e: React.MouseEvent<HTMLButtonElement, MouseEvent>) => {
    try {
      await navigator.clipboard.writeText(node.textContent);
      setCopied(true);
      setTimeout(() => setCopied(false), 1000);
    } catch {
      setCopied(false);
    }
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <NodeViewWrapper key={attrs[ECodeBlockAttributeNames.ID]} className="code-block group/code relative">
      <div ref={toolbarRef} contentEditable={false} className="absolute top-2 right-2 z-10 flex gap-1">
        {showCode && (
          <div className="pointer-events-none opacity-0 transition-opacity group-focus-within/code:pointer-events-auto group-focus-within/code:opacity-100 group-hover/code:pointer-events-auto group-hover/code:opacity-100">
            <IconButton
              aria-label={copied ? "Copied code" : "Copy code"}
              variant="secondary"
              size="lg"
              icon={copied ? <TickOutline className="text-success-primary" /> : <CopyOutline />}
              onMouseDownCapture={(event) => {
                if (event.button !== 0 || !wasInside.current || !node.textContent.trim()) return;
                const { activeElement, defaultView } = event.currentTarget.ownerDocument;
                if (activeElement !== editor.view.dom && !toolbarRef.current?.contains(activeElement)) return;
                // Safari can blur the source or toolbar without focusing Copy code, removing it before the click.
                if (/\bVersion\/[\d.]+(?: Mobile\/\w+)? Safari\//.test(defaultView?.navigator.userAgent ?? "")) {
                  event.preventDefault();
                }
              }}
              onClick={(e) => void copyToClipboard(e)}
            />
          </div>
        )}
        {isMermaid && (
          <>
            <IconButton
              aria-label="Show diagram"
              aria-pressed={!showCode}
              variant={showCode ? "ghost" : "secondary"}
              size="lg"
              icon={<WorkflowsOutline />}
              onClick={() => {
                previewSelection.current = getSourceSelection(editor.state.selection, getPos());
                pendingExit.current = false;
                wasInside.current = false;
                setShowMermaidCode(false);
              }}
            />
            <IconButton
              aria-label="Show code"
              aria-pressed={showCode}
              variant={showCode ? "secondary" : "ghost"}
              size="lg"
              icon={<CodeOutline />}
              onClick={() => {
                previewSelection.current = undefined;
                // The button can blur the editor without taking focus.
                if (pendingExit.current) {
                  pendingExit.current = false;
                  wasInside.current = false;
                }
                setShowMermaidCode(true);
              }}
            />
          </>
        )}
      </div>

      <pre className={cn("my-2 rounded-lg bg-layer-3 p-4 text-primary", { hidden: !showCode, "pt-12": isMermaid })}>
        <NodeViewContent<"code"> as="code" className="whitespace-pre-wrap" />
      </pre>

      {isMermaid && (
        <div contentEditable={false} hidden={showCode}>
          <MermaidDiagram source={node.textContent} clearOnSourceChange={editor.isEditable} />
        </div>
      )}
    </NodeViewWrapper>
  );
}
