# 0006 — An offline mode on a 3B model

**Decision.** `LLM=ollama` runs the whole agent on `qwen2.5:3b` through Ollama: no key, no cost, on a 16 GB laptop with no GPU (measured: ~22 tokens/s generation, ~20 s per call). Code builds the options from validated hypotheses; the small model only chooses one and explains why, with output constrained to a JSON schema.

**Why.** (1) A judge without an API key can still run the agent for real. (2) It is the strongest evidence that the safety does not come from model quality: the same Cedar policy, taint rules and verifier wrap a 3B model, and the eval reports both modes side by side. (3) Raptors' Garage Inference was won by exactly this pattern: small models inside a mostly deterministic system.

**Pitfalls handled.** Ollama silently truncates prompts beyond `num_ctx` (default 4096) — we set it per call and check `prompt_eval_count`; `format` and `tools` are never sent together; JSON is validated and retried once, then the agent escalates.
