#!/usr/bin/env python3
"""Measure generation speed of a model served by LM Studio's local server.

  bench.py                 benchmark the model that is already loaded
  bench.py --model ID      benchmark a specific loaded model
  bench.py --list          show every model with its state, quantization, and context

It refuses to benchmark a model that is not loaded, because asking for one makes LM Studio
load it and that can push another model out of memory. Standard library only, Python 3.9+.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("LMSTUDIO_URL", "http://127.0.0.1:1234").rstrip("/")
PROMPT = "Explain how a hash table handles collisions, in about 150 words."


def call(path, payload=None, timeout=600):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def models():
    return call("/api/v0/models", timeout=10).get("data", [])


def main():
    p = argparse.ArgumentParser(prog="bench.py", description="Benchmark a model loaded in LM Studio.")
    p.add_argument("--model", help="model id as shown by --list (default: the loaded model)")
    p.add_argument("--tokens", type=int, default=200, help="tokens to generate per run (default 200)")
    p.add_argument("--runs", type=int, default=2, help="number of runs (default 2)")
    p.add_argument("--prompt", default=PROMPT)
    p.add_argument("--list", action="store_true", help="list models and exit")
    p.add_argument("--allow-load", action="store_true", help="benchmark even if the model must be loaded first")
    a = p.parse_args()

    try:
        ms = models()
    except (urllib.error.URLError, OSError, ValueError) as e:
        print("Cannot reach LM Studio at %s (%s). Start the server with: lms server start" % (BASE, e), file=sys.stderr)
        return 1

    if a.list:
        print("%-42s %-11s %-8s %-9s %s" % ("MODEL", "STATE", "QUANT", "MAX CTX", "LOADED CTX"))
        for m in ms:
            if m.get("type") in ("llm", "vlm"):
                print("%-42s %-11s %-8s %-9s %s" % (m.get("id"), m.get("state"), m.get("quantization") or "-",
                                                     m.get("max_context_length") or "-", m.get("loaded_context_length") or "-"))
        return 0

    loaded = [m for m in ms if m.get("state") == "loaded" and m.get("type") in ("llm", "vlm")]
    if a.model:
        target = next((m for m in ms if m.get("id") == a.model), None)
        if not target:
            print("No model with id '%s'. Run with --list to see the ids." % a.model, file=sys.stderr)
            return 1
    elif len(loaded) == 1:
        target = loaded[0]
    else:
        print("%d models are loaded. Name one with --model ID (see --list)." % len(loaded), file=sys.stderr)
        return 1
    if target.get("state") != "loaded" and not a.allow_load:
        print("'%s' is not loaded. Benchmarking it would make LM Studio load it, which can push the model you "
              "are running on out of memory. Load it deliberately first (see the skill), or add --allow-load."
              % target["id"], file=sys.stderr)
        return 1

    print("Benchmarking %s  (%s, context %s)  %d run(s) of %d tokens"
          % (target["id"], target.get("quantization") or "?", target.get("loaded_context_length") or "?", a.runs, a.tokens))
    speeds = []
    for i in range(1, a.runs + 1):
        started = time.time()
        try:
            r = call("/api/v0/chat/completions", {
                "model": target["id"], "messages": [{"role": "user", "content": a.prompt}],
                "max_tokens": a.tokens, "temperature": 0, "stream": False})
        except (urllib.error.URLError, OSError, ValueError) as e:
            print("Run %d failed: %s" % (i, e), file=sys.stderr)
            return 1
        wall = time.time() - started
        stats, usage = r.get("stats") or {}, r.get("usage") or {}
        out = usage.get("completion_tokens") or 0
        tps = stats.get("tokens_per_second") or (out / wall if wall else 0)
        ttft = stats.get("time_to_first_token")
        speeds.append(tps)
        print("  run %d: %6.1f tokens/s   first token %s   %d tokens out, %d in   %.1fs total"
              % (i, tps, ("%.2fs" % ttft) if ttft is not None else "n/a", out, usage.get("prompt_tokens") or 0, wall))
    print("Average: %.1f tokens/s" % (sum(speeds) / len(speeds)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
