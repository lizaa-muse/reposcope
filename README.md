# RepoScope

A long-context security research workbench built on SubQ **Savant** (4M-token
reasoning model) and **Snap** (Decisions API). It turns a whole repository
into evidence-graded vulnerability *hypotheses* a human can verify — instead
of pretending one giant prompt is an audit.

## Why not one giant call?

We measured it. Same repository snapshot (~985K prompt tokens, Linkwarden):

| Approach | Result |
|---|---|
| One call: "find the vulnerabilities" | 19m26s, all 65,536 output tokens spent reasoning, **0 chars of answer** |
| Same, reasoning effort `low` | 20m07s, **1 finding**, truncated mid-sentence |
| **RepoScope hybrid** | architecture map (96.2% mechanical source-reference validity over 293 citations; 30-citation semantic sample: 15 direct, 15 partial, 0 contradicting) + 14 structured candidates + adversarial triage in 1.6s |

And on a pinned old release with a publicly known SSRF advisory
(Linkwarden v2.12.2, GHSA-5qpc-x7rv-hvmp), the targeted investigation
rediscovered the advisory's component **without being told it existed** —
plus 6 more era-appropriate candidates, every citation valid.

## Pipeline

1. **Snapshot** — pin a checkout, emit one text file: explicit
   `===== FILE: path =====` markers, original line numbers, docs → manifests
   → config → source → tests. Binaries/locales/build output excluded.
2. **Map** — Savant reads the whole snapshot once: architecture, trust
   boundaries, entry points, data flows, ranked investigation plan.
   Hypotheses are banned from this step; evidence citations are mandatory.
3. **Investigate** — focused file subsets (~25K tokens) per attack surface.
   Output is strict JSON: data flow, existing controls, counterarguments,
   missing evidence, smallest decisive experiment, severity ≠ confidence.
   Refuted hypotheses are reported as refuted, not hidden.
4. **Triage** — Snap's Decisions API scores every candidate
   (classification / verify-first probability / severity) in ~2 seconds.
   In our run its two "refuted" verdicts matched the two candidates Savant
   itself had marked refuted.
5. **Verify (human)** — survivors get a local PoC. Nothing is a finding
   until it reproduces. Confirmed issues in current code are disclosed
   privately to maintainers, never demoed.

## Run it

```bash
export SUBQ_API_KEY=...
python3 reposcope.py map snapshot.txt prompts/01-global-map.txt map.md
python3 snapshot.py /path/to/pinned/checkout .
python3 reposcope.py investigate subset.txt prompts/02-targeted-investigation.txt candidates.json
python3 reposcope.py triage candidates.json triage.json
```

## Lessons baked in

- Reasoning bills as output and eats naive budgets: `max_tokens` must cover
  reasoning + answer (32K map / 65K targeted JSON worked).
- Stream long generations; non-streaming connections get closed.
- Snap is not a chat model — `POST /v1/systemone` returns typed answers and
  probabilities. That makes it a real triage layer, not a chatbot.
- Mechanical citation checking (file exists, line in range) catches
  hallucinated references before a human ever reads the candidate.
  That is reference validity, not proof the lines support the claim —
  sample-check semantics separately (we did: 30 citations, 0 contradictions).

Built with Savant + Snap during the free weekend, 12 Dec 2026.
Total API spend for the whole experiment: $0.00 (run inside SubQ's free-access window; account balance unchanged).

Prompt templates in `prompts/` are generalized: fill in the `<...>`
placeholders (including the hypotheses from your own map) before use.
Unverified hypotheses about current code are never published — see
`verification.md` for what a verified, already-patched example looks like.
