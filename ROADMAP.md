# ShelfBlazer roadmap

What is planned, possible and parked. What has been released is in [CHANGELOG.md](CHANGELOG.md), the design decisions are in [docs/design.md](docs/design.md),
and how to run it is in [README.md](README.md). Nothing here is a promise or a date.

## Next

### Large inventories (high priority)
ShelfBlazer reads every record file into memory when it starts, and again whenever a commit arrives from outside the app (a maintenance
command, a restore, a manual edit). Measured on a laptop with invented records:

| Records | Start, or after an outside commit | List page | Fuzzy search | Saving a record |
|---|---|---|---|---|
| 2,500 | 0.4 s | 25 ms | 45 ms | 0.1 s |
| 20,000 | 3–4 s | 85 ms | 0.25 s | 0.3 s |
| 100,000 | 30–40 s | 0.5 s | 1.5 s | 1.3 s |

Fine for a few thousand records, slow from tens of thousands. The plan, in order:
1. **A cache that survives restarts**, and reloading only the files a commit changed (`git diff` between the two commits) instead of all of them. This removes the long waits, which are the main problem.
2. **A SQLite index** (full-text search, sorting, filters) so that lists and searches no longer scan every record.
3. If saving is still slow, a lighter commit path for very large repositories.
The files in git stay the only source of truth: the cache and the index can always be thrown away and rebuilt.

Git itself is not the limit at this scale: committing one record takes 0.16 s with 2,500 records and 0.43 s with 100,000 (its index file
grows to about 9 MB). Most of the time spent saving goes to the app's own work, mainly the duplicate check against every record.
With the cache and the index, about 100,000 records should stay comfortable for a team. Beyond several hundred thousand records, or
with many saves per second, git becomes the bottleneck (each commit rewrites its index, and saves wait for each other); that is where a
database-backed system fits better.

### UI polish
The look is settled: one flat style (warm paper, hairlines, dense, one accent colour per type; Day/Night/Auto, sidebar and folding menu, mono IDs, chips, avatars, cards view, contrast and flatness tests).
Still open: forms with inline help and grouped sections, a quick-view side panel, a column picker for each person (the type page sets the columns for everybody), an icon choice per type.

### Possible features (none started)
- **Administrator MCP** (design 18.3): administrator tools on a separate `/mcp/admin` for an administrator's own agent (types, users, bulk work), with the same two-step writes. The member endpoint is built so this is an addition.
- **Checks, next steps:** tune each group's rules on its curated data; a similarity score on names if the rules prove too rigid (design 19.5); a rules editor on the Types page instead of editing the file.
- **Groups** for permissions (for example "chem-team") if roles are not enough; today a type is open to all, or to administrators.
- **`shelfblazer purge`** (design 16.4): remove a record, a file or a text from the history for good. Archive is the only removal in the app, and a type with any records (archived included) cannot be removed until this exists.
- **History extras:** difference against the previous version, a "restore this version" button, more than the last 30 entries.
- **Computed fields that can be filtered on the server** (today they are shown and sorted, not searched).
- **Per-person column choice and saved filters** on list pages.
- **Label and QR printing**, e-mail based password reset.
- **Ordering and stock alerts:** what is running low, what has been ordered and by whom.
- **Links with an electronic lab notebook**, so that an experiment points to the records of the material it used.

### Housekeeping
- A full lock file for the server image.

## Parked
- **Automated backup** of the data repository (a nightly push or archive, and a restore test): design sections 11 and 16.5.
- **Static read-only export** (rebuild a static site after each save) as a fallback viewer: design section 12.
- **An independent review of the authentication code** before an instance is exposed beyond a trusted network.
