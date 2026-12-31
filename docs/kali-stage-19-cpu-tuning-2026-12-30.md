# KALI Stage 19 — CPU Inference Tuning Sweep (Phase 2)

Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs (Snapdragon X),
16 GB RAM, CPU-only Ollama 0.40.21.
Model: `qwen2.5-coder:1.5b` (fastest installed model, to keep the sweep short),
`num_ctx = 8192`, 8 output tokens, unique nonce per request (prefix cache
cannot inflate prefill).

Companion to `docs/kali-stage-18-agent-ollama-speed-plan-2026-12-30.md`
Phase 2.

## Method

`scripts/bench_ollama.py` was extended with `--threads`, `--batch`,
`--prompt-file`, and `--repeat`. A short "warmup" request loads the runner for
each option combination, then the measured request sends a 1,525-token prompt
(or 2,956-token prompt) with Ollama timing fields.

## Results — 1,525-token prompt, `num_thread = 4`

| `num_batch` | Prefill tok/s | Decode tok/s | Wall (s) |
|---:|---:|---:|---:|
| 64 | 56.3 | 37.4 | 27.3 |
| 128 | 60.5 | 37.8 | 25.4 |
| 256 | 60.9 | 40.1 | 25.2 |
| 512 | **62.9** | 36.1 | 24.5 |

An earlier run of the same grid under load showed lower absolute numbers
(batch 64: 40.9, batch 256: 44.6); the relative ordering held.

## Results — 2,956-token prompt

| Options | Prefill tok/s | Decode tok/s | Wall (s) |
|---|---:|---:|---:|
| Ollama defaults | 60.8 | 33.4 | 48.9 |
| explicit `num_batch=512` | 61.9 | 32.4 | 48.0 |

The defaults are already effectively `num_thread = 4` / `num_batch = 512` on
this host (the Ollama log reports `n_threads = 4 (n_threads_batch = 4) / 8`).

## `num_thread = 8` — pathological

Setting `num_thread = 8` on this 8-logical-CPU host did not finish within
180–600 s for the same 1,525-token prompt that completes in ~25 s at 4 threads
(two attempts timed out). Ollama auto-selects the physical-core count (4);
forcing all logical CPUs is harmful here.

## Decision

- **No runtime change.** The tuned defaults are already the best measured
  combination; `num_batch = 512` only matches the default within noise.
- Do **not** set `num_thread` (the default 4 is correct; 8 stalls).
- The gateway does not inject `num_thread` or `num_batch`; the measured
  winner is the server default.

## Files

- `scripts/bench_ollama.py` — thread/batch/prompt-file/repeat options.
- Raw output: `~/.capy/work/stage19_sweep_2k*.out`,
  `~/.capy/work/stage19_4k_*.out`.
