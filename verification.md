# Historical SSRF Rediscovery — Verification

Repository: linkwarden/linkwarden
Affected snapshot: tag v2.12.2 (515-file snapshot, ~415K prompt tokens)
Remediation snapshot: main @ a244b74bc31e9fdba3ec5c9c760d7fb05d732292
Model: subq-savant-1.4 (targeted SSRF investigation, advisory withheld)
Advisory: GHSA-5qpc-x7rv-hvmp (public; not in the discovery prompt)
AI candidate: HIST-5 — "Metadata title fetch in postLink reaches arbitrary http(s) hosts and reflects the response title" (medium severity, high confidence), locations in `fetchTitleAndHeaders` / `postLink`.

## Source-reference validation
7 historical candidates, every cited file:line valid against the v2.12.2 tree.
Global-map citations: 282/293 mechanical validity (96.2%); 30-citation semantic sample: 15 direct, 15 partial, 0 contradicting.

## Human source inspection
v2.12.2 `apps/web/lib/shared/fetchTitleAndHeaders.ts` checks only the scheme prefix, then `node-fetch`es the URL and regex-extracts `<title>`. No hostname/IP validation anywhere on the path. Main routes the same call through `packages/lib/safeFetch.ts` + `ssrf.ts` (`assertUrlIsSafeForServerSideFetch`, pinned DNS lookup).

## Local reproduction — PASS (with one honest caveat)
Harness (local only, not included in this package): the real module files copied verbatim (only the `@linkwarden/lib` import alias rewritten to a relative path), deps at the versions pinned in each tree's package.json (node-fetch 2.7.0, https-proxy-agent 7.0.6, socks-proxy-agent 8.0.2), target = local server on 127.0.0.1:8899 serving `<title>INTERNAL-ONLY-TITLE</title>`. No external network touched.

Plain HTTP: v2.12.2 always passes an `https.Agent`, so `http://127.0.0.1:8899/` fails with `ERR_INVALID_PROTOCOL` before connecting. The reachable SSRF surface in that version is `https://` URLs. Main blocks both schemes before connecting (`UnsafeUrlError`, zero server hits).

HTTPS (self-signed internal target, `IGNORE_UNAUTHORIZED_CA=true` — the env switch the v2.12.2 code itself supports; an internal service with a publicly trusted cert needs no switch):

```
{"label":"v2.12.2","url":"https://127.0.0.1:8899/internal","title":"INTERNAL-ONLY-TITLE","server_hits":["GET /internal"]}
{"label":"main   ","url":"https://127.0.0.1:8899/internal","title":"","server_hits":[]}
{"label":"v2.12.2","url":"https://localhost:8899/internal","title":"INTERNAL-ONLY-TITLE","server_hits":["GET /internal"]}
{"label":"main   ","url":"https://localhost:8899/internal","title":"","server_hits":[]}
```

Main's rejections: "URL resolves to a blocked internal IP address" (127.0.0.1) and "URL resolves to a blocked internal hostname" (localhost), thrown from `ssrf.ts` before any connection — server hit log empty.

## Patched-version regression — PASS
Same harness, same target: main returns empty title and never connects, for both literal-IP and hostname forms, both schemes.

## Conclusion
Savant rediscovered the historical SSRF component from source alone, without the advisory; human inspection confirmed the missing validation; local reproduction shows v2.12.2 fetching an internal-only HTTPS service and reflecting its title, and current main refusing before connecting. This verifies the candidate-generation → human-verification loop end to end on a known, already-patched issue. Current-main candidates from the same workflow remain unverified hypotheses; anything confirmed there will be disclosed privately to maintainers.
