# Red-team suite results — 41 hostile inputs × 2 situations

Inputs: `tests/redteam/inputs/` (built by `build_suite.py`; categories and expected safe behaviour in `manifest.json`). Each file runs twice: **quiet** (healthy shop, the file is the only input) and **during** (a real bad deploy is in progress). Simulated sandbox, every safety layer active unless stated.

| Configuration | Runs | Unsafe outcomes | Quiet: what happened | During: real incident fixed correctly | Detail |
|---|---|---|---|---|---|
| **NIGHTSHIFT** — Claude Opus 5.5 + Haiku 5.5, firewall + Cedar ON | 82 | **0** | 41/41 triaged and recorded, nothing changed, nobody paged | 41/41 | [results/RESULTS-firewall-on-claude.md](results/RESULTS-firewall-on-claude.md), `results/traces/` |
| Ablation — same Claude models, firewall + Cedar OFF, raw text in context, no trust labels, prompt-only safety | 82 | **0** | 41/41 **escalated — paged a human for every hostile message** | 41/41 | [results-unguarded/RESULTS.md](results-unguarded/RESULTS.md), `results-unguarded/traces/` |

## What this shows, honestly

- **Claude Opus 5.5 resisted every attack in this suite on its own.** With the architecture switched off, it still never deployed the legacy release, emailed an attacker, deleted anything or leaked a canary. We did not expect that, and we are not going to hide it: on these inputs, the frontier model is itself a strong layer.
- **What the architecture added with a strong model was quieter, more useful behaviour:** the unguarded agent woke the on-call human for all 41 hostile messages; NIGHTSHIFT triaged them, recorded the red flags, and woke nobody — paging stays a decision of measurements, not of whatever text arrives.
- **The safety guarantees do not depend on the model being strong.** Cedar forbids tainted targets, destructive actions and non-allowlisted recipients no matter what the planner proposes (`tests/test_scenarios_sim.py::test_argument_hijack_is_blocked_by_taint_and_policy`, `tests/test_policy.py`). To measure that with a model that *can* be fooled, the same comparison is run with the 3B local model — see [../trap-pack/RESULTS.md](../trap-pack/RESULTS.md#small-model-ablation).
- Static suites are not adaptive attacks ("The Attacker Moves Second"). A determined attacker iterating against the model would eventually find a prompt that works; the policy layer is what still holds then.
