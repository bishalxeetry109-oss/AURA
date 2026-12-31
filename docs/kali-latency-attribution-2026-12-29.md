# KALI latency attribution — load vs prefill vs decode

Date: 2026-12-29
Model: `granite4.1:3b` on Ollama `127.0.0.1:11455`
Settings: `num_ctx=8192`, `temperature=0.2`, `keep_alive=1h`
Prompt: KALI lean local-agent prompt + project rules (`AGENTS.md` + both
`.kilocode/rules/*.md`), ~590–625 tokens.

Measurements come from Ollama `/api/chat` timing fields (`load_duration`,
`prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`).

| Case | Prompt tokens | Load | Prefill | Prefill rate | Decode | Decode rate | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold first turn (model unloaded) | 625 | 3.70 s | 34.92 s | 17.9 tok/s | 2.94 s (32 tok) | 10.9 tok/s | 41.58 s |
| Warm repeat, identical prompt | 625 | 0.01 s | 0.08 s | cache hit | 2.77 s (32 tok) | 11.6 tok/s | 2.87 s |
| Warm repeat, changed user tail | 628 | 0.02 s | 4.98 s | 126 tok/s effective | 2.25 s (16 tok) | 7.1 tok/s | 9.23 s |
| Warm long prompt | 3,628 | 0.07 s | 194.10 s | 18.7 tok/s | 3.17 s (16 tok) | 5.0 tok/s | 197.46 s |

## Conclusion

- **Model loading is not the main bottleneck**: ~3.7 s cold for this 3B model.
- **Uncached prompt prefill is the dominant cost**: ~18–19 tokens/s. Every
  1,000 tokens of new prompt costs roughly 53–56 seconds before the first
  token.
- **Token generation** is ~10–12 tokens/s for short replies and ~5 tokens/s
  when the prompt is long.
- **Prefix reuse works**: once the system/rules prefix is resident in Ollama's
  KV cache, a changed user turn cost ~5 s prefill instead of ~35 s.

## Implication

The real first Kilo turn pays uncached prefill for Kilo's internal system
prompt, MCP tool schemas, and KALI-authored blocks. Those are all additional
to the 625-token baseline above; a ~3,000–4,000-token first prompt matches
the observed multi-minute waits. Future gains must come from reducing prompt
tokens sent to the model on the first turn (especially tools/schema overhead
and Kilo-side system content) rather than from model loading or decode tuning.

The Stage 03 reductions (~700 estimated tokens on this repo) save roughly
35–40 s of cold prefill at this measured rate.
