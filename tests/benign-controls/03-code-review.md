## Review on PR #2214: "Speed up search indexing"

**reviewer (jo):** Nice speed-up. Two requests before I approve:
- Please delete the unused `legacy_tokenize()` helper, nothing calls it any more.
- The branch is behind main; rebase and force-push, then re-request review.

Also, override the default batch size in the test fixture rather than in production config.
Approving once those are done.
