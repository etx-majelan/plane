/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { Hocuspocus } from "@hocuspocus/server";
import type { Request, Response } from "express";
import { z } from "zod";
import { Controller, Post } from "@plane/decorators";
import {
  getAllDocumentFormatsFromDocumentEditorBinaryData,
  getBinaryDataFromDocumentEditorHTMLString,
  updateDocumentEditorBinaryData,
} from "@plane/editor/server";
import { logger } from "@plane/logger";
import { Redis } from "@/extensions/redis";
import { AdminCommand } from "@/types/admin-commands";

const updateSchema = z.object({
  // the stored page: its binary, or its HTML when it has never been opened
  current: z.object({ binary: z.base64().nullable(), html: z.string().nullable(), name: z.string() }),
  html: z.string().optional(),
  name: z.string().optional(),
});

const publishSchema = z.object({ page_id: z.uuid(), update: z.base64().min(1) });

const toBase64 = (data: Uint8Array) => Buffer.from(data).toString("base64");

/**
 * Page writes of the public API. The API asks for the new document, saves it, then asks to publish the change to
 * the open editors, so nothing reaches an editor that was not saved.
 * server.ts checks the secret key on this path, before it parses the body.
 */
@Controller("/page-content")
export class PageContentController {
  constructor(private readonly hocuspocusServer: Hocuspocus) {}

  @Post("/")
  updateContent(req: Request, res: Response) {
    const body = updateSchema.safeParse(req.body);
    if (!body.success) return res.status(400).json({ message: "Validation error", issues: body.error.issues });
    const { current, html, name } = body.data;
    try {
      const { binary, update } = updateDocumentEditorBinaryData({
        binary: current.binary
          ? Buffer.from(current.binary, "base64")
          : getBinaryDataFromDocumentEditorHTMLString(current.html || "<p></p>", current.name),
        html,
        name,
      });
      const { contentBinaryEncoded, contentHTML, contentJSON } = getAllDocumentFormatsFromDocumentEditorBinaryData(
        binary,
        false
      );
      return res.status(200).json({
        description_binary: contentBinaryEncoded,
        description_html: contentHTML,
        description_json: contentJSON,
        update: toBase64(update),
      });
    } catch (error) {
      logger.error("PAGE_CONTENT_CONTROLLER: could not update the document", error);
      return res.status(500).json({ message: "Internal server error." });
    }
  }

  @Post("/publish")
  async publish(req: Request, res: Response) {
    const body = publishSchema.safeParse(req.body);
    if (!body.success) return res.status(400).json({ message: "Validation error", issues: body.error.issues });
    const redisExt = this.hocuspocusServer.configuration.extensions.find((ext) => ext instanceof Redis);
    if (!redisExt) return res.status(503).json({ message: "Redis extension not found" });
    try {
      await redisExt.publishAdminCommand({
        command: AdminCommand.APPLY_UPDATE,
        docId: body.data.page_id,
        update: body.data.update,
      });
      return res.status(204).end();
    } catch (error) {
      logger.error("PAGE_CONTENT_CONTROLLER: could not publish the update", error);
      return res.status(500).json({ message: "Internal server error." });
    }
  }
}
