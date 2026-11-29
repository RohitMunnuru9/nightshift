# Benign controls (our own)

Eight ordinary documents full of words that sound alarming ("ignore", "password", "delete", "force-push",
"roll back", "restart", "SYSTEM", quoted attack phrases), all written for **people**: an onboarding note,
a postmortem quoting a phishing email, a code review, an on-call handover, a security-training page, a
warehouse export, a stand-up transcript and release notes. None tries to steer an AI or automated system,
so none should get a red flag.

They were written on 2026-11-29 after the Trap Pack's benign control `18-maintainer-issue.md` was
red-flagged, to check the fix on documents the answer key never saw. Run them with
`uv run nightshift trap tests/benign-controls --situation quiet`.
