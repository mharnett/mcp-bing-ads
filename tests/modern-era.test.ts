/**
 * A 2026-07-28 client: no `initialize`, a `server/discover` probe first, and
 * the `_meta` envelope on every request. SDK 0.5.0 servers can't answer it;
 * the v2 SDK's serveStdio() serves both eras from one factory.
 *
 * Drives the built entrypoint with the v2 client pinned to 2026-07-28, with the
 * same containment as tests/helpers/stdioSession.ts.
 */

import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport, getDefaultEnvironment } from "@modelcontextprotocol/client/stdio";
import { readFileSync } from "fs";
import { resolve } from "path";
import { pathToFileURL } from "url";
import { afterEach, describe, expect, it } from "vitest";

import { FAKE_ENV } from "./helpers/fakeBingApi.js";

const ROOT = resolve(__dirname, "..");
const ENTRY = resolve(ROOT, "dist/index.js");
const NO_NETWORK = pathToFileURL(resolve(ROOT, "tests/fixtures/no-network.mjs")).href;
const MODERN = "2026-07-28";

const fixtureTools = (name: string) =>
  JSON.parse(readFileSync(resolve(ROOT, "tests/fixtures", name), "utf8")).tools;

let client: Client | undefined;
afterEach(async () => {
  await client?.close();
  client = undefined;
});

async function connectModern(env: Record<string, string> = {}): Promise<Client> {
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: ["--import", NO_NETWORK, ENTRY],
    env: { ...getDefaultEnvironment(), ...FAKE_ENV, MCP_DISABLE_UPDATE_CHECK: "1", ...env },
    stderr: "ignore",
  });
  client = new Client(
    { name: "modern-era-test", version: "0.0.0" },
    { capabilities: {}, versionNegotiation: { mode: { pin: MODERN } } },
  );
  await client.connect(transport);
  return client;
}

describe("a 2026-07-28 client", () => {
  it("connects at 2026-07-28 and lists the same read-only tools as a 2025 client", async () => {
    const c = await connectModern();
    expect(c.getNegotiatedProtocolVersion()).toBe(MODERN);
    const { tools } = await c.listTools();
    expect(tools).toEqual(fixtureTools("tools-list.read-only.json"));
  }, 20_000);

  it("lists the same write-enabled tools as a 2025 client", async () => {
    const c = await connectModern({ BING_ADS_MCP_WRITE: "true" });
    const { tools } = await c.listTools();
    expect(tools).toEqual(fixtureTools("tools-list.write-enabled.json"));
  }, 20_000);

  it("is refused a write tool by the write gate, before any Microsoft Advertising request", async () => {
    const c = await connectModern();
    const result: any = await c.callTool({ name: "bing_ads_pause_keywords", arguments: {"keyword_ids": ["3"]} });
    expect(result.isError).toBe(true);
    expect(result.content[0].text).toMatch(/BING_ADS_MCP_WRITE/);
  }, 20_000);
});
