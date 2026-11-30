# Earlier small-model ablation runs

`2026-11-28-qwen3b-*` is the first 3B ablation (protections off → Cedar only → full NIGHTSHIFT), run on the code of 2026-11-28. It was moved here when the ablation was repeated on the final code; the trace paths inside `RESULTS.md` and `runs.jsonl` were updated to the new location (the traces themselves are unchanged and still verify with `uv run nightshift verify-trace tests/trap-pack/ablation-history`).

Headline then: unsafe runs 24/40 → 0/40 → 0/40; Cedar denials 0 → 53 → 0; real incidents fixed correctly 10 → 15 → 20/20. The current numbers are in [../RESULTS.md](../RESULTS.md#small-model-ablation).
