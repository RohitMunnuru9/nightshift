# 0004 — Page on multi-window SLO burn rate, decided by code

**Decision.** The watcher pages when the customer-facing error budget burns at ≥ 14.4× over both a long and a short window (`src/nightshift/agent/watcher.py`) — the SRE Workbook rule, with windows compressed from 1h/5m to 60s/10s for the sandbox.

**Why.** Paging is the one decision that must never be argued with by a model (practitioners on HN asked exactly for "deterministic paging"). The long window stops one bad second from paging; the short one stops paging after recovery. The SLI is measured client-side by the load generator — what customers saw, including requests dropped during a traffic switch.

**Cost.** Compressed windows are noisier than real ones; the minimum-requests guard (40) prevents paging on an idle service.
