# KALI Stage 16 — Model Benchmark and Recommendation

Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs, 16 GB RAM,
CPU-only Ollama 0.40.21, Kilo CLI 7.8.40.
Companion to `docs/kilo-ollama-speed-plan-2026-12-30.md` Phase 3.

## Method

Speed: `python scripts/bench_ollama.py --model granite4.1:3b --model
qwen2.5-coder:3b --model qwen2.5-coder:1.5b --ctx 8192 --tokens 64`
(unique nonce per request so the prefix cache cannot inflate prefill numbers).

Quality: the Stage 04 auto-graded harness from
`agent-performance-audit-2026-12-29.md` — four runnable Python tasks graded by
executing the returned code against hidden tests (fix `dedupe`, write
`parse_semver` with `ValueError` handling, write `is_balanced`, fix a binary
search).

## Speed at 8192 context

| Model | Prefill tok/s | Decode tok/s | Wall (64-token run) |
|---|---:|---:|---:|
| `granite4.1:3b` (current default) | 27.2 | 18.2 | 9.5 s |
| `qwen2.5-coder:3b` | 36.3 | 21.7 | 8.4 s |
| `qwen2.5-coder:1.5b` | **70.1** | **39.5** | 4.4 s |

## Quality (Stage 04 graded tasks)

| Model | Score | Mean TTFT | Mean total | Notes |
|---|---:|---:|---:|---|
| `granite4.1:3b` | 4/4 | 3.76 s | 8.62 s | Fastest correct 3B mean total |
| `qwen2.5-coder:3b` | 4/4 | 3.44 s | 10.70 s | Correct, higher generation throughput |
| `qwen2.5-coder:1.5b` | 3/4 | 1.88 s | 4.94 s | Failed the `parse_semver` validation case |

## Decision

- **Default stays `granite4.1:3b`.** The 1.5B model is ~2.6× faster at prefill
  and ~2.2× faster at decode, but it failed the quality gate (3/4) — the plan's
  rule is to keep the default unless quality passes.
- **`qwen2.5-coder:3b` is the recommended faster alternative** for users who
  want roughly 30% faster prefill/decode: it also scored 4/4. It is not
  auto-selected; users pick it in the model selector.
- No configuration, picker default or model was changed; no models were
  downloaded.

Caveat: the quality gate is four unit-level tasks, not long-horizon multi-file
work. If a broader graded suite becomes available, rerun it before changing
the default.

## Files

- `scripts/bench_ollama.py` (existing harness; unchanged)
- Raw output: `C:\Users\Bishal\.capy\work\stage16_bench_ollama.out`
