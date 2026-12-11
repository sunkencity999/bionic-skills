---
name: local-llm-ops
display-name: Local LLM Ops
description: "Manage local LLMs in LM Studio: list, load, unload, and download models, check memory fit, set context length, benchmark tokens per second, and test the local API. Also covers Ollama and MLX when installed."
---
# Local LLM Ops

This Mac runs models through LM Studio. The command-line tool is `lms` (at `~/.lmstudio/bin/lms` if the shell cannot find it). The local server speaks the OpenAI API at `http://127.0.0.1:1234/v1` and LM Studio's own API at `http://127.0.0.1:1234/api/v0`.

## The rule that comes first

You are running on one of these models. Before any load or unload, run:

```
lms ps
```

The model with status `GENERATING` is almost certainly you. Never unload it, never run `lms unload --all`, and never load another model unless you have confirmed there is memory for both. If the model you run on is pushed out of memory, this session dies in the middle of the task.

## Look

| Need | Command |
|---|---|
| Models loaded now, with size and context | `lms ps` |
| Models on disk | `lms ls` |
| State, quantization, and context of every model | `python3 ~/.lmstudio/skills/local-llm-ops/bench.py --list` |
| Is the server up | `lms server status` |
| Total memory in GB | `echo $(( $(sysctl -n hw.memsize) / 1073741824 ))` |
| Memory pressure now | `memory_pressure \| tail -1` |
| Free disk for downloads | `df -h ~` |
| Recent server log | `lms log stream` runs forever, so do not use it. Read the files in `~/.lmstudio/server-logs/` |

## Load a model

1. Estimate first. This loads nothing:
   ```
   lms load <model-key> --estimate-only -c <context length>
   ```
2. Add the estimate to the sizes shown by `lms ps`. Keep the total under about 80% of total memory. If it does not fit, tell the user and suggest a smaller quantization or a shorter context. Do not try it anyway.
3. Load with an explicit context and an idle timeout, so it frees its memory by itself:
   ```
   lms load <model-key> -c 32768 --ttl 1800 -y
   ```
4. Confirm with `lms ps`.

Context length costs memory and slows the first response. Use what the task needs, not the model's maximum.

## Unload a model

`lms unload <identifier>` with the identifier from `lms ps`. Check first that it is not the `GENERATING` model. If the user wants the model you run on replaced, explain that the session will end, and let the user switch models in the Bionic model picker.

## Download a model

Downloads are tens of gigabytes. Ask the user before starting one, and state the size and the free disk space.

- Search and choose: `lms get <name>` (for example `lms get qwen/qwen3.8-27b`).
- A specific quantization: `lms get <name>@q4_k_m`.
- Apple MLX build only: add `--mlx`. GGUF only: add `--gguf`.
- From Hugging Face: `lms get <full Hugging Face URL>`.

Choosing a quantization: 8-bit (`Q8_0`) is close to full quality and roughly the parameter count in gigabytes. `Q4_K_M` is about half that size with a small quality loss, and is the usual choice when the 8-bit file does not fit. On this Apple Silicon Mac, MLX builds usually generate faster than GGUF at the same size.

## Benchmark

```
python3 ~/.lmstudio/skills/local-llm-ops/bench.py
```

It measures tokens per second and time to first token on the model that is already loaded. Options: `--model ID`, `--tokens 200`, `--runs 2`. It refuses a model that is not loaded, for the reason in the first rule.

A benchmark shares the model with any session that is generating, including yours, so numbers taken while you work are lower than the model's best. To compare two models fairly, run the same command for each and report both lines.

## Test the API

```
curl -s http://127.0.0.1:1234/v1/models | head -c 600
curl -s http://127.0.0.1:1234/v1/chat/completions -H "Content-Type: application/json" -d '{"model":"<id from lms ps>","messages":[{"role":"user","content":"Say OK"}],"max_tokens":8}'
```

Use the id of a loaded model. Naming a model that is not loaded makes LM Studio load it on demand, which again risks pushing yours out. Code that needs an OpenAI-style endpoint uses base URL `http://127.0.0.1:1234/v1` and any non-empty API key.

## Ollama and MLX

Check what is installed before using either: `which ollama mlx_lm.generate`.

- Ollama: `ollama list`, `ollama ps`, `ollama pull <model>`, `ollama run <model> "prompt"`. Its server is `http://127.0.0.1:11434`.
- MLX: it lives in a project's own virtual environment, often named `mlx-venv`. Activate that environment, then `mlx_lm.generate --model <path or repo> --prompt "..."`. Read the `project-scout` skill to find the project and its environment.

Ollama and MLX keep their own copies of model files and use the same memory as LM Studio. Count their loaded models in the memory check above.

## Afterwards

Log what you changed, for example: `python3 ~/.lmstudio/skills/memory/mem.py log "Downloaded qwen/qwen3.8-27b@q4_k_m (16 GB) and benchmarked it at 41 tokens/s" --tags llm`. Save a benchmark result worth keeping with `mem.py remember`.
