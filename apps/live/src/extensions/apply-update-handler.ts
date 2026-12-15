/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { Extension, onConfigurePayload } from "@hocuspocus/server";
import * as Y from "yjs";
import { logger } from "@plane/logger";
import { Redis } from "@/extensions/redis";
import { REDIS_TRANSACTION_ORIGIN } from "@/lib/yjs/redis-origin";
import { AdminCommand } from "@/types/admin-commands";
import type { ApplyUpdateCommandData } from "@/types/admin-commands";

/**
 * Brings a page change saved by the public API into the open copies of the page, on every live server.
 */
export class ApplyUpdateHandler implements Extension {
  name = "ApplyUpdateHandler";
  priority = 999;

  async onConfigure({ instance }: onConfigurePayload) {
    const redisExt = instance.configuration.extensions.find((ext) => ext instanceof Redis);
    if (!redisExt) {
      logger.warn("[APPLY_UPDATE_HANDLER] Redis extension not found");
      return;
    }
    redisExt.onAdminCommand<ApplyUpdateCommandData>(AdminCommand.APPLY_UPDATE, ({ docId, update }) => {
      const document = instance.documents.get(docId);
      if (!document) return;
      // With this origin Hocuspocus sends the change to the open editors but does not store or relay it again.
      Y.applyUpdate(document, Buffer.from(update, "base64"), REDIS_TRANSACTION_ORIGIN);
    });
  }
}
