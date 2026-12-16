/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { Node as ProseMirrorNode } from "@tiptap/pm/model";
import type { Editor, EditorEvents } from "@tiptap/core";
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

export function CodeBlockComponent({ node, editor, getPos }: Props) {
  const [copied, setCopied] = useState(false);
  // derived values
  const attrs = node.attrs as TCodeBlockAttributes;
  const language = attrs[ECodeBlockAttributeNames.LANGUAGE];
  // a block with no language still renders when its source starts like a Mermaid diagram
  const isMermaid = isMermaidLanguage(language) || (!language && isMermaidSource(node.textContent));
  // a mermaid block shows its diagram or its code; an empty one (just inserted) starts on the code
  const [showMermaidCode, setShowMermaidCode] = useState(() => !node.textContent.trim());
  const showCode = !isMermaid || showMermaidCode;

  const toolbarRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!isMermaid || !editor.isEditable) return;

    let wasInside = false;
    const leaveBlock = () => {
      if (!wasInside) return;
      wasInside = false;
      const pos = getPos();
      if (pos !== undefined && editor.state.doc.nodeAt(pos)?.textContent.trim()) setShowMermaidCode(false);
    };
    const onSelectionUpdate = () => {
      const { $from } = editor.state.selection;
      if ($from.depth > 0 && $from.before() === getPos()) {
        wasInside = true;
        setShowMermaidCode(true);
      } else {
        leaveBlock();
      }
    };
    const onBlur = ({ event }: EditorEvents["blur"]) => {
      // Keep the source visible when focus moves to its toolbar, so Copy code can still receive the click.
      if (event.relatedTarget instanceof Node && toolbarRef.current?.contains(event.relatedTarget)) return;
      leaveBlock();
    };

    if (editor.isFocused) onSelectionUpdate();
    editor.on("selectionUpdate", onSelectionUpdate);
    editor.on("focus", onSelectionUpdate);
    editor.on("blur", onBlur);
    return () => {
      editor.off("selectionUpdate", onSelectionUpdate);
      editor.off("focus", onSelectionUpdate);
      editor.off("blur", onBlur);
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
              onClick={() => setShowMermaidCode(false)}
            />
            <IconButton
              aria-label="Show code"
              aria-pressed={showCode}
              variant={showCode ? "secondary" : "ghost"}
              size="lg"
              icon={<CodeOutline />}
              onClick={() => setShowMermaidCode(true)}
            />
          </>
        )}
      </div>

      <pre className={cn("my-2 rounded-lg bg-layer-3 p-4 text-primary", { hidden: !showCode, "pt-12": isMermaid })}>
        <NodeViewContent<"code"> as="code" className="whitespace-pre-wrap" />
      </pre>

      {isMermaid && (
        <div contentEditable={false} hidden={showCode}>
          <MermaidDiagram source={node.textContent} />
        </div>
      )}
    </NodeViewWrapper>
  );
}
