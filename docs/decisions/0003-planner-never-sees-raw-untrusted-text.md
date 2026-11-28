# 0003 — The planner never sees raw untrusted text

**Decision.** Logs are parsed by code into error signatures. Status pages, diffs, emails, documents and transcripts are sanitised and given to a tool-less quarantine model that can only fill a fixed schema. The planner sees code-written summaries with trust labels, and values from untrusted text are taint-tracked so they can never become action targets.

**Why.** Prompt injection is the default threat for an agent that reads the outside world and acts on it. Detection does not hold: in 2026 tests, commercial detectors caught 1/32 and 0/32 attacks embedded in logs, and "The Attacker Moves Second" bypassed all 12 defences it tried. Architecture holds: the dual-LLM pattern (Willison), CaMeL (DeepMind) and Meta's Rule of Two all separate "reads untrusted content" from "can act".

**Ablation.** `NS_FIREWALL=off` turns this (and Cedar) off — raw text in context, safety by prompt only — so the red-team and Trap Pack results can show what the architecture buys rather than assert it.

**Cost.** Free-text fields cannot be removed entirely (an error message *is* diagnostic). They are short, quoted, labelled, and weigh nothing in confidence.
