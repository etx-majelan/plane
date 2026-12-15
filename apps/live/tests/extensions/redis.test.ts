/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { EventEmitter } from "node:events";
import { OutgoingMessage } from "@hocuspocus/server";
import type { Hocuspocus, onConfigurePayload } from "@hocuspocus/server";
import { expect, it, vi } from "vitest";

const subscriber = new EventEmitter();
vi.mock("@/redis", () => ({
  redisManager: { getClient: () => ({ options: {}, duplicate: () => subscriber }) },
}));
vi.mock("@/lib/wait-for-redis", () => ({ waitForRedisReady: vi.fn() }));

const { Redis } = await import("@/extensions/redis");

const receive = (channel: string, data: Buffer) =>
  Promise.all(subscriber.listeners("messageBuffer").map((listener) => listener(Buffer.from(channel), data)));

it("reads page channels as page updates and leaves the admin channel alone", async () => {
  Object.assign(subscriber, { subscribe: vi.fn() });
  const documents = { get: vi.fn() };
  await new Redis().onConfigure({ instance: { documents } as unknown as Hocuspocus } as unknown as onConfigurePayload);

  await receive(
    "hocuspocus:admin",
    Buffer.from(JSON.stringify({ command: "apply_update", docId: "p", update: "AAA=" }))
  );
  expect(documents.get).not.toHaveBeenCalled();

  const update = new OutgoingMessage("page-id").writeBroadcastStateless("hello").toUint8Array();
  await receive("hocuspocus:page-id", Buffer.concat([Buffer.from([0]), Buffer.from(update)]));
  expect(documents.get).toHaveBeenCalledWith("page-id");
});
