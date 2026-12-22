# Changelog

## [2.0.0](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.3.5...mcp-bing-ads-v2.0.0) (2026-12-22)


### ⚠ BREAKING CHANGES

* requires Node 20 or later.

### Features

* move to MCP TypeScript SDK v2 (@modelcontextprotocol/server 2.6) and zod 4 ([#47](https://github.com/mharnett/mcp-bing-ads/issues/47)) ([e940179](https://github.com/mharnett/mcp-bing-ads/commit/e940179076e1e299c3f83cf9e3b30a298391e3e4))

## [1.3.5](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.3.4...mcp-bing-ads-v1.3.5) (2026-11-26)


### Bug Fixes

* keep the rotated refresh token out of security's arguments ([#42](https://github.com/mharnett/mcp-bing-ads/issues/42)) ([07a72e7](https://github.com/mharnett/mcp-bing-ads/commit/07a72e7e2d7512fbc7239417ed40027ed428d99f))
* token helpers listen on loopback only and print no token ([#41](https://github.com/mharnett/mcp-bing-ads/issues/41)) ([9b162ed](https://github.com/mharnett/mcp-bing-ads/commit/9b162ed9342804f4fd2693e7866b1f0a21abd9b0))

## [1.3.4](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.3.3...mcp-bing-ads-v1.3.4) (2026-11-22)


### Bug Fixes

* read report ZIPs whose sizes are in a data descriptor ([#30](https://github.com/mharnett/mcp-bing-ads/issues/30)) ([a739a8f](https://github.com/mharnett/mcp-bing-ads/commit/a739a8f25bac6bd451cf8152c4d836e080e40a13))
* send pino logs to stderr under piped stdio ([#29](https://github.com/mharnett/mcp-bing-ads/issues/29)) ([eddd14b](https://github.com/mharnett/mcp-bing-ads/commit/eddd14bb58166f90f3852d9796855fed6ff42075))
* send shared negatives once; test the gate, bid read-back and report parser at the dispatch ([#27](https://github.com/mharnett/mcp-bing-ads/issues/27)) ([f8a45f6](https://github.com/mharnett/mcp-bing-ads/commit/f8a45f6a8cdc45b99e7e1147b29257a8b0b515cb))

## [1.3.3](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.3.2...mcp-bing-ads-v1.3.3) (2026-11-14)


### Bug Fixes

* start from env vars alone when config.json is absent ([#24](https://github.com/mharnett/mcp-bing-ads/issues/24)) ([dd3e82c](https://github.com/mharnett/mcp-bing-ads/commit/dd3e82c18b5a735f95cc0f16cf03761ca61ec61e))

## [1.3.2](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.3.1...mcp-bing-ads-v1.3.2) (2026-10-30)


### Bug Fixes

* mark truncated report arrays; read back budget writes ([#20](https://github.com/mharnett/mcp-bing-ads/issues/20)) ([c59cb88](https://github.com/mharnett/mcp-bing-ads/commit/c59cb88ce17c8f3cf8a8e3e2aa157f2058467383))

## [1.3.1](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.3.0...mcp-bing-ads-v1.3.1) (2026-10-27)


### Bug Fixes

* **device-token:** --keychain-service option; never print the refresh token ([#17](https://github.com/mharnett/mcp-bing-ads/issues/17)) ([1d42c63](https://github.com/mharnett/mcp-bing-ads/commit/1d42c63a7b84feb65d03795a5b9071005deeaa71))

## [1.3.0](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.2.0...mcp-bing-ads-v1.3.0) (2026-09-04)


### Features

* **bidding:** add update_ad_group_cpc_bid with a bid precondition guard ([#12](https://github.com/mharnett/mcp-bing-ads/issues/12)) ([26013cb](https://github.com/mharnett/mcp-bing-ads/commit/26013cb2a84568d87aaeee066ebcc618b7e2bb66))

## [1.2.0](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.1.1...mcp-bing-ads-v1.2.0) (2026-09-03)


### Features

* read shared-list contents and campaign associations ([#9](https://github.com/mharnett/mcp-bing-ads/issues/9)) ([d7313f3](https://github.com/mharnett/mcp-bing-ads/commit/d7313f3a3f436b0bdbfb306b79d2395b1c219c20))


### Bug Fixes

* correct REST mutation URLs that 404ed on all three write tools ([#8](https://github.com/mharnett/mcp-bing-ads/issues/8)) ([ca43dd4](https://github.com/mharnett/mcp-bing-ads/commit/ca43dd471af04b07432e5a380575ec535a166901))
* **reports:** campaign_ids filter was silently ignored ([#10](https://github.com/mharnett/mcp-bing-ads/issues/10)) ([ac0b4ba](https://github.com/mharnett/mcp-bing-ads/commit/ac0b4ba536a0349102f520b3df04845c72aa84a0))
* zero-row reports (Success with no ReportDownloadUrl) hang until timeout ([#6](https://github.com/mharnett/mcp-bing-ads/issues/6)) ([e4bb325](https://github.com/mharnett/mcp-bing-ads/commit/e4bb325b07b5beb703bb117ce8cb75539aca4090))

## [1.1.1](https://github.com/mharnett/mcp-bing-ads/compare/mcp-bing-ads-v1.1.0...mcp-bing-ads-v1.1.1) (2026-07-09)


### Bug Fixes

* budget validation, GAQL mutation blocking, future date checks, limit caps ([da8d128](https://github.com/mharnett/mcp-bing-ads/commit/da8d1286bde7ea80ea21a8ba6f10178e422f3e48))
* **critical:** require account_id on write operations ([59a072e](https://github.com/mharnett/mcp-bing-ads/commit/59a072e509288efc19215c617206538a30403696))
* **critical:** use TimeoutStrategy.Aggressive to actually abort hung requests ([db52390](https://github.com/mharnett/mcp-bing-ads/commit/db52390bdf92156c3f1a93ad672be6eb3da81afe))
* drop unused file:../mcp-updatenotifier dependency ([#3](https://github.com/mharnett/mcp-bing-ads/issues/3)) ([fc4a84c](https://github.com/mharnett/mcp-bing-ads/commit/fc4a84ce0957a0ea8d9506c50dcc32698d867d82))
* error server prefix, isError consistency, validateCredentials, CHANGELOG ([6c07766](https://github.com/mharnett/mcp-bing-ads/commit/6c0776678d71b7e7859924f2bafe6df7dc274935))
* error size limits, safeResponse mutation, budget docs, CHANGELOG, security warnings ([48f1a23](https://github.com/mharnett/mcp-bing-ads/commit/48f1a2370636fb7e09d4141d49c18ab3486f990c))
* ID validation, path resolution, health tools, descriptions ([15c7392](https://github.com/mharnett/mcp-bing-ads/commit/15c7392c0af75553fa46af4e52c1cc91d0d59649))
* Node 18.18 minimum, env var trimming, unhandledRejection, TTY guard ([9c3433f](https://github.com/mharnett/mcp-bing-ads/commit/9c3433f80291b474f95594291164b36761f9d898))
* README accuracy, env var docs, dependency cleanup ([440f2ff](https://github.com/mharnett/mcp-bing-ads/commit/440f2ff56574bf6715232159d363242d46526841))
* resolve import and export issues from cascade failure ([39d4003](https://github.com/mharnett/mcp-bing-ads/commit/39d40032e289760ee7b8dd8a59d80b02cd051a4c))
* startup checks, credential redaction, schema hardening, format validation ([eed8c3b](https://github.com/mharnett/mcp-bing-ads/commit/eed8c3b12c8daec41b679a0b8d0a22120c6b38fb))
* stderr logging, Linux/Docker compat, SIGPIPE, version fallback ([60add35](https://github.com/mharnett/mcp-bing-ads/commit/60add35bb24d11f8199646a8ea6f65426a7d034c))
* version field, safeResponse loop, auth retry, SIGTERM handling ([26e5811](https://github.com/mharnett/mcp-bing-ads/commit/26e5811f8007dca30b2db2de73a35e1642f4f935))

## [1.1.0] - 2026-04-18

### Added
- **Read-only by default**: mutating tools (`bing_ads_pause_keywords`, `bing_ads_update_campaign_budget`, `bing_ads_add_shared_negatives`) are now hidden from the tool list and refused at call time unless `BING_ADS_MCP_WRITE=true` is set in the server environment.
- New `writeGate.ts` module with `isWriteTool`, `isWriteEnabled`, `filterTools`, `assertWriteAllowed`, and `WRITE_TOOLS` set.
- Startup log line reports current write-mode status.
- Drift-alarm test asserts every registered tool in `tools.ts` is classified as either a write or a read tool, so adding a new tool without classifying it fails CI.

### Security
- Foot-gun mitigation: prevents casual write actions (pausing keywords, editing budgets) from a passing chat request. Writes are now opt-in per server instance.

## [1.0.12] - 2026-04-04

### Security
- Error responses now pass through `safeResponse` to prevent oversized error payloads
- `safeResponse` deep-clones before truncation to avoid mutating original data

### Fixed
- Budget unit documentation clarified in tool descriptions

## [1.0.8] - 2026-04-09

### Added
- Published to npm
- CLI flags (--help, --version)
- SIGTERM/SIGINT graceful shutdown
- Env var trimming and validation

### Security
- Shell injection fix in token rotation
- All logging to stderr (stdout reserved for MCP protocol)
- Auth errors not retried (fail fast on 401/403)
