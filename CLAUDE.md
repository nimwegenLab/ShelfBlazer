# Working on ShelfBlazer

ShelfBlazer is written by Claude Code. These are the house rules; the README explains the product and its layout, `docs/design.md` the decisions behind it.

- **Tests first, all of them green.** While working and before a commit, run `.venv/bin/python run_tests.py --changed` (what your changes call for; `--since <ref>` also counts commits). Run everything (`run_tests.py`) before a release, and don't run two full suites at once. `run_tests.py <word>` runs only the files whose name contains it. Every behaviour change comes with a test. Never weaken a test to make it pass.
- **Keep the boundaries.** The core (`packages/shelfblazer`) has no web code; a web feature module imports the core and the shared helpers, not another feature. `app/tests/test_boundaries.py` enforces this: if it fails, move the shared code, or list the link there with its reason.
- **Rules live in one place.** Permissions in `perms.py`, checks before saving in `checks.review`, record files in `recordfile.py`. The assistant's tools (`mcp_tools.py`) call the same store as the pages; a new page or tool must be covered by `app/tests/test_visibility_matrix.py`.
- **Nothing is tied to one group.** Behaviour comes from type settings, never from field or type names; a group's wording goes in its data repository. `app/tests/test_generic_text.py` checks the pages.
- **Records are never deleted** (archived instead), and every change is one git commit under the person who made it.
- **Document what changes.** A line under *Unreleased* in `CHANGELOG.md` for anything a user or an administrator notices, with an *Upgrading* note when the format in `data/` changes. Update the README and `docs/design.md` where behaviour changes.
- **Versions** are semantic (the rule is at the top of `CHANGELOG.md`: a new capability or a step for the person upgrading is a MINOR release, anything else a PATCH) and live in `app/pyproject.toml` and `packages/pyproject.toml`; a test checks that they agree with `CHANGELOG.md`.
- **Plain words** in pages, help and docs: short sentences, the person's point of view, no jargon where a common word works.
- No secrets, personal data or host names in the repository.
