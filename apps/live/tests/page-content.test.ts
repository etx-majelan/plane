/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { AddressInfo } from "node:net";
import { createServer } from "node:http";
import type { Hocuspocus, onConfigurePayload } from "@hocuspocus/server";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import * as Y from "yjs";
import {
  getAllDocumentFormatsFromDocumentEditorBinaryData,
  getBinaryDataFromDocumentEditorHTMLString,
} from "@plane/editor/server";
import type { AdminCommandHandler } from "@/types/admin-commands";

const SECRET = "test-secret";
const PAGE_ID = "1f1b0c5e-6a0e-4b3a-9a55-0f3b1d2c4e5f";

vi.mock("@/env", () => ({
  env: {
    PORT: 0,
    LIVE_BASE_PATH: "/live",
    COMPRESSION_LEVEL: 6,
    COMPRESSION_THRESHOLD: 1024,
    CORS_ALLOWED_ORIGINS: "",
    LIVE_SERVER_SECRET_KEY: "test-secret",
  },
}));
vi.mock("@/redis", () => ({ redisManager: { initialize: vi.fn(), disconnect: vi.fn() } }));
const hocuspocus = vi.hoisted(() => ({ configuration: { extensions: [] as unknown[] }, documents: new Map() }));
vi.mock("@/hocuspocus", () => ({
  HocusPocusServerManager: { getInstance: () => ({ initialize: async () => hocuspocus }) },
}));
vi.mock("@/controllers", async () => ({
  CONTROLLERS: [(await import("@/controllers/page-content.controller")).PageContentController],
}));

const { Server } = await import("@/server");
const { Redis } = await import("@/extensions/redis");
const { ApplyUpdateHandler } = await import("@/extensions/apply-update-handler");

type TContent = {
  description_binary: string;
  description_html: string;
  description_json: { type: string };
  update: string;
};
const contentOf = async (response: Response) => (await response.json()) as TContent;
const formats = (binary: Uint8Array) => getAllDocumentFormatsFromDocumentEditorBinaryData(binary, true);
const toBase64 = (data: Uint8Array) => Buffer.from(data).toString("base64");

describe("page-content routes", () => {
  let baseUrl: string;
  let http: ReturnType<typeof createServer>;
  const publish = vi.fn<(channel: string, message: string) => Promise<number>>(() => Promise.resolve(2));

  beforeAll(async () => {
    const redis = Object.create(Redis.prototype) as InstanceType<typeof Redis>;
    Object.assign(redis, { pub: { publish }, ADMIN_CHANNEL: "hocuspocus:admin", adminHandlers: new Map() });
    hocuspocus.configuration.extensions.push(redis);
    const server = new Server();
    await server.initialize();
    http = createServer((server as unknown as { app: Parameters<typeof createServer>[1] }).app);
    await new Promise<void>((resolve) => http.listen(0, resolve));
    baseUrl = `http://127.0.0.1:${(http.address() as AddressInfo).port}/live/page-content`;
  });
  afterAll(() => http.close());
  beforeEach(() => publish.mockClear());

  const post = (path: string, body: unknown, secret: string | null = SECRET) =>
    fetch(`${baseUrl}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(secret ? { "live-server-secret-key": secret } : {}) },
      body: JSON.stringify(body),
    });

  it("refuses callers without the secret", async () => {
    expect((await post("/", {}, null)).status).toBe(401);
    expect((await post("/publish/", {}, "wrong")).status).toBe(401);
    expect(publish).not.toHaveBeenCalled();
  });

  it("answers 400 on a malformed body", async () => {
    expect((await post("/", { html: "<p>a</p>" })).status).toBe(400);
    expect((await post("/publish/", { page_id: "x", update: "AA==" })).status).toBe(400);
  });

  it("returns the new document of a stored page", async () => {
    const binary = getBinaryDataFromDocumentEditorHTMLString("<p>old</p>", "Title");
    const response = await post("/", {
      current: { binary: toBase64(binary), html: null, name: "Title" },
      html: "<p>new</p>",
      name: "Renamed",
    });
    expect(response.status).toBe(200);
    const data = await contentOf(response);
    expect(data.description_html).toContain(">new</p>");
    expect(data.description_json.type).toBe("doc");
    const { contentHTML, titleHTML } = formats(Buffer.from(data.description_binary, "base64"));
    expect(contentHTML).toBe(data.description_html);
    expect(titleHTML).toBe("Renamed");
  });

  it("accepts a body above the default limit, for a page never opened", async () => {
    const html = `<p>${"long ".repeat(60_000)}</p>`;
    const response = await post("/", { current: { binary: null, html: "<p>old</p>", name: "Title" }, html });
    expect(response.status).toBe(200);
    expect((await contentOf(response)).description_html).not.toContain("old");
  });

  it("publishes an update that reaches the open copies without being stored again", async () => {
    const binary = getBinaryDataFromDocumentEditorHTMLString("<p>old</p>", "Title");
    const data = await contentOf(
      await post("/", { current: { binary: toBase64(binary), html: null, name: "Title" }, html: "<p>new</p>" })
    );
    expect((await post("/publish/", { page_id: PAGE_ID, update: data.update })).status).toBe(204);
    const message = JSON.parse(publish.mock.calls[0][1]);
    expect(message).toMatchObject({ command: "apply_update", docId: PAGE_ID });

    const open = new Y.Doc();
    Y.applyUpdate(open, binary);
    const origins: unknown[] = [];
    open.on("update", (_update, origin) => origins.push(origin));
    hocuspocus.documents.set(PAGE_ID, open);
    await new ApplyUpdateHandler().onConfigure({ instance: hocuspocus as unknown as Hocuspocus } as onConfigurePayload);
    const handlers = (hocuspocus.configuration.extensions[0] as { adminHandlers: Map<string, AdminCommandHandler> })
      .adminHandlers;
    await handlers.get("apply_update")!(message);
    expect(formats(Y.encodeStateAsUpdate(open)).contentHTML).toBe(data.description_html);
    expect(origins).toEqual(["__hocuspocus__redis__origin__"]);
    await handlers.get("apply_update")!({ ...message, docId: "not-loaded" });
  });
});
