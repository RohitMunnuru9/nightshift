"""Model engines. Three interchangeable backends behind one interface:

* claude — Claude Opus 5.5 plans (multi-step tool use), Claude Haiku 5.5 reads untrusted text.
* ollama — a local model (default qwen2.5:3b) chooses from code-built options; no key, no cost.
* fake   — deterministic rules, no model at all; used by tests and CI.

The safety layers (policy, taint, verifier, kill switch) are identical for all three.
"""
from .base import BudgetExceeded, CostMeter, Usage

__all__ = ["BudgetExceeded", "CostMeter", "Usage", "make_engine"]


def make_engine(cfg, meter: CostMeter):
    kind = cfg.llm
    if kind == "claude":
        from .claude import ClaudeEngine
        return ClaudeEngine(cfg, meter)
    if kind == "ollama":
        from .ollama import OllamaEngine
        return OllamaEngine(cfg, meter)
    from .fake import FakeEngine
    return FakeEngine()
