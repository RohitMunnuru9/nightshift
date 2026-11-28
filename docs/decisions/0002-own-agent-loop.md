# 0002 — Our own agent loop instead of a framework or a hosted agent

**Decision.** The planner loop (`src/nightshift/agent/incident.py`) is ~100 lines of our own code over the Anthropic Messages API, not LangGraph/CrewAI and not a hosted agent runtime.

**Why.** The safety properties live *between* the model and the world: provenance and taint on every argument, a Cedar decision, a cancellable commit delay, verification and undo, a signed trace event at each step, and a kill switch that must cancel an in-flight request. Each of these has to wrap every single tool call, in our process, against a local sandbox. A framework that owns the loop would have to be bent around all of them; a hosted loop would put the kill switch and the policy on the other side of a network.

**Cost.** We re-implement retries, budgets and turn limits ourselves (`src/nightshift/resilience.py`, `src/nightshift/models/base.py`). That code is small and tested.
