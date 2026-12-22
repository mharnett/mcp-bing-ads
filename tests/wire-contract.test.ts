/**
 * What an MCP client sees on the wire, byte for byte, so an SDK upgrade can't
 * change the tool surface without a visible diff.
 *
 * tests/fixtures/tools-list.*.json are the raw `result` of tools/list from the
 * server built on @modelcontextprotocol/sdk 0.5.0, captured before the move to
 * the v2 @modelcontextprotocol/server. After an intended change to the tool
 * definitions, replace them with the new result and review the diff: it is
 * what npm users get.
 *
 * Containment: see tests/helpers/stdioSession.ts.
 */

import { describe, expect, it } from "vitest";
import { readFileSync } from "fs";
import { createRequire } from "module";
import { resolve } from "path";

import { WRITE_TOOLS } from "../src/writeGate.js";
import { parseLine, runStdioSession, type Step } from "./helpers/stdioSession.js";

const TEST_TIMEOUT_MS = 30_000;
const WRITE_MODE = { BING_ADS_MCP_WRITE: "true" };

const snapshot = (name: string): string =>
  readFileSync(resolve(__dirname, "fixtures", `tools-list.${name}.json`), "utf8").trimEnd();
const toolsListLine = (name: string): string => `{"result":${snapshot(name)},"jsonrpc":"2.0","id":2}`;

const toolsList: Step = { method: "tools/list", params: {} };
const call = (name: string, args?: unknown): Step => ({ method: "tools/call", params: { name, arguments: args } });

describe("initialize and tools/list", () => {
  // SDK 0.5.0 answered 2024-11-05 to every one of these.
  it.each(["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"])(
    "protocol %s: negotiated as asked, read-only tool list byte-identical",
    async (protocolVersion) => {
      const { answers, stderr } = await runStdioSession([toolsList], { protocolVersion });

      expect(parseLine(answers[0])?.result, stderr).toMatchObject({
        protocolVersion,
        capabilities: { tools: {} },
        serverInfo: { name: "mcp-bing-ads" },
      });
      expect(answers[1]).toBe(toolsListLine("read-only"));
    },
    TEST_TIMEOUT_MS,
  );

  it(
    "write mode: tool list byte-identical",
    async () => {
      const { answers } = await runStdioSession([toolsList], { env: WRITE_MODE });
      expect(answers[1]).toBe(toolsListLine("write-enabled"));
    },
    TEST_TIMEOUT_MS,
  );
});

describe("write gate on the built server (BING_ADS_MCP_WRITE unset)", () => {
  it(
    "refuses every write tool over stdio, whatever the arguments",
    async () => {
      const names = [...WRITE_TOOLS].sort();
      expect(names.length).toBe(4);
      const loaded = {"account_id": "100000001", "campaign_id": "1", "ad_group_id": "2", "keyword_ids": ["3"], "daily_budget": 50, "cpc_bid": 1.5, "negatives": ["x"], "list_id": "4"};

      const { answers, stderr } = await runStdioSession(names.map((name) => call(name, loaded)));

      const refusals = answers.slice(1).map((line) => {
        const result = parseLine(line)?.result;
        const text = String(result?.content?.[0]?.text ?? "");
        let message = text;
        try {
          message = JSON.parse(text).message ?? text;
        } catch {
          // plain-text refusal
        }
        return { isError: result?.isError, text: message };
      });
      expect(refusals.length, stderr).toBe(names.length);
      refusals.forEach((refusal, i) => {
        expect(refusal.isError, names[i]).toBe(true);
        expect(refusal.text, names[i]).toContain(`Tool "${names[i]}" is a write operation.`);
        expect(refusal.text, names[i]).toContain("BING_ADS_MCP_WRITE");
      });
    },
    TEST_TIMEOUT_MS,
  );
});

describe("stdout through a session of failures", () => {
  it(
    "carries one JSON-RPC answer per request and nothing else, and the server survives malformed calls",
    async () => {
      const steps: Step[] = [
        { method: "ping" },
        call("bing_ads_list_campaigns", {}),
        call("no_such_tool", {}),
        { method: "tools/call", params: { arguments: {} } },
        call("bing_ads_list_campaigns", "not-an-object"),
        { method: "resources/list", params: {} },
        { method: "no/such/method" },
        toolsList,
      ];

      const { stdoutLines, answers, stderr, exitedEarly } = await runStdioSession(steps, {
        protocolVersion: "2025-11-25",
        env: { LOG_LEVEL: "debug" },
      });

      expect(exitedEarly, stderr).toBe(false);
      expect(stdoutLines.filter((line) => parseLine(line)?.jsonrpc !== "2.0")).toEqual([]);
      expect(stdoutLines.map((line) => parseLine(line).id)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);

      const [, ping, apiFailure, unknownTool, noName, badArguments, resources, unknownMethod, listed] = answers.map(parseLine);
      expect(ping.result).toEqual({});
      // The read tool got past the gate and failed at the refused token request, as a tool error.
      expect(apiFailure.result.isError).toBe(true);
      expect(unknownTool.result.isError).toBe(true);
      expect(unknownTool.result.content[0].text).toContain("Unknown tool: no_such_tool");
      // A call the SDK can't parse is a protocol error. 0.5.0 sent -32603
      // (internal error); v2 sends -32602 (invalid params), the right code.
      expect(noName.error.code).toBe(-32602);
      expect(badArguments.error.code).toBe(-32602);
      expect(resources.error.code).toBe(-32601);
      expect(unknownMethod.error.code).toBe(-32601);
      expect(listed.result.tools.length).toBe(JSON.parse(snapshot("read-only")).tools.length);
    },
    TEST_TIMEOUT_MS,
  );
});

describe("the zod the SDK loads", () => {
  // The v2 SDK accepts zod ^4.2, so an older lockfile can keep a zod below
  // 4.6.6, the fix for the array parser GHSA-mrhx-c7xc-m3w5 is about.
  it("is at or past 4.6.6", () => {
    const sdk = createRequire(import.meta.url).resolve("@modelcontextprotocol/server");
    const { version } = createRequire(sdk)("zod/package.json");
    const [major, minor, patch] = version.split(".").map(Number);
    expect(major * 1e6 + minor * 1e3 + patch, `zod ${version}`).toBeGreaterThanOrEqual(4_006_006);
  });
});
