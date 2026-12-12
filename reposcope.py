#!/usr/bin/env python3
"""RepoScope — long-context security research workbench on SubQ Savant + Snap.

Pipeline (each step is a separate, inspectable artifact):
  1. snapshot   pin a repo checkout into one text file with file markers + line numbers
  2. map        Savant reads the whole snapshot -> architecture / trust-boundary map
  3. investigate Savant reads a focused file subset -> JSON candidate hypotheses
  4. triage     Snap Decisions API scores every candidate (classification,
                verify-first probability, severity) in ~2 seconds

Candidates are hypotheses, never findings. A human verifies survivors with a
local PoC before anything is reported. Confirmed issues in current code go to
maintainers as private disclosures.

Usage:
  export SUBQ_API_KEY=...
  python3 reposcope.py snapshot  <repo_dir> <out.txt>
  python3 reposcope.py map       <snapshot.txt> <prompt.txt> <out.md>
  python3 reposcope.py investigate <subset.txt> <prompt.txt> <out.json>
  python3 reposcope.py triage    <candidates.json> <out.json>

Notes learned the hard way (12 Dec 2026, Linkwarden @ ~985K prompt tokens):
  - Naive one-call "find the vulnerabilities" burns the entire output budget
    on reasoning (65,536/65,536 tokens, 0 chars of answer; retry at low
    reasoning effort: 1 finding, truncated, 20 minutes).
  - Streaming is required for long generations; non-streaming disconnects.
  - max_tokens must budget reasoning + answer: 32K worked for the map,
    65K for targeted JSON. Snap is not a chat model: POST /v1/systemone.
"""
import json
import os
import sys
import urllib.request

BASE = "https://api.subq.ai"


def api_key() -> str:
    key = os.environ.get("SUBQ_API_KEY")
    if not key:
        sys.exit("set SUBQ_API_KEY first")
    return key


def stream_chat(payload: dict) -> dict:
    payload = dict(payload, stream=True, stream_options={"include_usage": True})
    req = urllib.request.Request(
        BASE + "/v1/chat/completions",
        data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key()}"})
    parts, usage, finish = [], None, None
    with urllib.request.urlopen(req, timeout=1200) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            chunk = json.loads(data)
            if chunk.get("usage"):
                usage = chunk["usage"]
            for choice in chunk.get("choices", []):
                if choice.get("delta", {}).get("content"):
                    parts.append(choice["delta"]["content"])
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
    return {"content": "".join(parts), "usage": usage, "finish_reason": finish}


def savant(prompt: str, body: str, max_tokens: int) -> dict:
    return stream_chat({
        "model": "subq-savant-1.4",
        "messages": [{"role": "user", "content": prompt + "\n" + body}],
        "max_tokens": max_tokens,
    })


def cmd_map(snapshot_path: str, prompt_path: str, out_path: str) -> None:
    result = savant(open(prompt_path).read(), open(snapshot_path).read(), 32768)
    open(out_path, "w").write(result["content"])
    print(json.dumps({"usage": result["usage"],
                      "finish_reason": result["finish_reason"],
                      "content_chars": len(result["content"])}))


def cmd_investigate(subset_path: str, prompt_path: str, out_path: str) -> None:
    result = savant(open(prompt_path).read(), open(subset_path).read(), 65536)
    content = result["content"]
    try:
        candidates = json.loads(content)
    except json.JSONDecodeError:
        # salvage complete objects from a truncated array
        dec, idx, candidates = json.JSONDecoder(), content.find("[") + 1, []
        while True:
            while idx < len(content) and content[idx] in " \n\r\t,":
                idx += 1
            if idx >= len(content) or content[idx] == "]":
                break
            try:
                obj, end = dec.raw_decode(content, idx)
            except json.JSONDecodeError:
                break
            candidates.append(obj)
            idx = end
    json.dump(candidates, open(out_path, "w"), indent=1)
    print(json.dumps({"usage": result["usage"],
                      "finish_reason": result["finish_reason"],
                      "candidates": len(candidates)}))


def cmd_triage(candidates_path: str, out_path: str) -> None:
    candidates = json.load(open(candidates_path))
    state = ("Candidate vulnerability hypotheses from an AI audit. None "
             "reproduced yet. Judge each independently and adversarially.\n\n"
             + json.dumps(candidates, indent=1))
    questions = {}
    for c in candidates:
        cid = c["candidate_id"]
        questions[f"{cid}__classification"] = {
            "type": "choice",
            "instructions": f"Classify candidate {cid} ({c['title']}) for human verification triage.",
            "criteria": {
                "strong": "Evidence supports it; verify first with a PoC",
                "plausible-incomplete": "A real gap may exist but a link in the chain is unproven",
                "likely-false-positive": "Probably not exploitable as described",
                "refuted": "The cited evidence itself disproves it",
                "duplicate": "Covered by another candidate",
            },
        }
        questions[f"{cid}__verify_first"] = {
            "type": "noul",
            "instructions": f"Is candidate {cid} worth a human researcher's PoC time?",
            "criteria": {
                "true": "Plausible exploitable impact with realistic preconditions",
                "false": "Weak evidence, unrealistic preconditions, or negligible impact",
            },
        }
        questions[f"{cid}__severity"] = {
            "type": "score",
            "instructions": f"Realistic severity of candidate {cid} if true, typical deployment.",
            "criteria": ["none", "low", "medium", "high", "critical"],
        }
    payload = {"model": "subq-snap-1.3", "state": state, "questions": questions}
    req = urllib.request.Request(
        BASE + "/v1/systemone", data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key()}"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        result = json.loads(resp.read())
    json.dump(result, open(out_path, "w"), indent=1)
    print(json.dumps({"usage": result.get("usage"),
                      "questions": len(questions)}))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "snapshot":
        sys.exit("use snapshot.py (generalized builder) for this step")
    elif cmd == "map":
        cmd_map(*args)
    elif cmd == "investigate":
        cmd_investigate(*args)
    elif cmd == "triage":
        cmd_triage(*args)
    else:
        sys.exit(f"unknown command: {cmd}")
