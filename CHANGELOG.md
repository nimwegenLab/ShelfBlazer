# Changelog

ShelfBlazer follows [Semantic Versioning](https://semver.org): `MAJOR.MINOR.PATCH`.
Until 1.0, the number follows what the person upgrading has to know:
- A **MINOR** release (`0.x.0`) brings a new capability (the AI assistant, personal collections), or needs something from the person upgrading: a change to the format in `data/`, a new setting they must make.
- A **PATCH** release (`0.x.y`) is everything else: fixes, and improvements to what is already there (keys, buttons, wording, scripts) that need nothing from the person upgrading, even when people notice them.
- When unsure, take PATCH.

A change to the record or type-definition format in `data/` always gets an **Upgrading** note.

To release: set the same version in `app/pyproject.toml` and `packages/pyproject.toml`, add a section below, commit, then tag `vMAJOR.MINOR.PATCH`.
(Reinstall with `pip install -e packages -e app` afterwards so the version shown in the app follows.)

## [Unreleased]

### Added
- **Booking.** A type can be made bookable on its Types page (a new *Booking* part of the settings: the longest booking, how many days ahead, and who may book). People then book its records in steps of 15 minutes: the record page has a **Book** link, the week is a table with a row for every quarter of an hour and a column for every day, and a booking may run over midnight and over several days. A time that is taken is refused, back to back is fine (but one person's bookings that touch count as one, so they cannot together run longer than the longest booking), and nobody can book in the past. The person who booked, or an administrator, cancels until the booking has ended; a cancelled booking stays in the file, marked. An administrator can block a time (for maintenance, say). Everybody who can see a record sees who booked it. **My bookings** (in the menu where something can be booked) lists a person's coming bookings. Only lab records can be booked; an archived record takes no new bookings, and its bookings are hidden from people who cannot see it. Click a free quarter of an hour (or drag over several) to fill in the form, and **One day** shows a single day for a phone; both are extras, the form works without them. The Help page explains it where something can be booked.
- **`SHELFBLAZER_TZ`**, an optional setting such as `Europe/Zurich`: the lab's time zone, which booking uses for "now". Without it, the server's time is used. A name that is not a time zone stops the server with a message. In the container, set `SB_TZ` in `.env`.

### Changed
- **Change a booking:** click your own entry on the calendar: a small window beside it has *From*, *To* and a cancel button (**Change** in the lists opens a page that also has the note). The same rules as a new booking; a booking that has begun keeps its start.
- **My bookings is a calendar** of your own bookings on all items, each item in its own colour, with the list of coming bookings below it. Click a free time on it (or drag over several, also over several days) to book: a small window asks which item, the time and a note. The same window books from the calendar of an item, and what is picked has the colour of the person who picks. When something is already booked at the time, the window says so in red and does not let the booking be sent. In the list of a bookable type, an item now opens its calendar (the **Details** tab is next to it); search, scan and ID links still open the details.
- `rename-prefix` also moves the bookings of the renamed records (the preview counts them). `move-to-personal` refuses a record that has bookings.
- **Types page, *Who may do what*:** the choices have shorter names ("Its creator and administrators" instead of a whole sentence) so they are not cut off on a phone; what each one means is written under it. The rules themselves are unchanged.
- **People have their own colour:** the first eight people to have an account get eight different colours, in the order the accounts were made, and keep them (a new account moves nobody). The colour is the same on the avatars of every page and in the booking calendars, where a line above the calendar says who has which. Before, a colour came from a code made from the person's ID, so two people could share one, and the menu avatar could differ from the one beside a record.

### Upgrading
- **A new folder in the data repository:** `bookings/<ID>/<year-month>.json`, next to `data/` and `config/`, created on the first booking. Nothing to do for a repository that has none. Backups that copy the whole repository include it; a backup that copies only `data/` and `config/` must add `bookings/`.
- **New type setting `bookable`** (`{"max_hours": 24, "days_ahead": 30, "who": "all"}`; each key is optional). Types without it behave as before. Switch it on on the Types page, or add it to `config/types/<type>.yaml`.
- **Set `SHELFBLAZER_TZ`** if the server's clock is not the lab's (a server often runs on UTC), or bookings are made at the wrong hour. Times in the booking files are the lab's wall-clock time: on the night the clocks change, a booking over that night can be an hour longer or shorter than it looks.

## [0.4.8] - 2026-12-09

Fixes from an authentication and access-control review (version 0.4.7).

### Security
- **Sign-up needs an administrator's approval.** Someone who knows the sign-up passphrase gets an account that cannot sign in until an administrator switches it on (Users page: a notice above the table, a *waiting* badge, and *Approve*). The person who tries to sign in with the right password is told it is waiting. Clear the sign-up passphrase once everyone is on board. The sign-up passphrase needs 12 characters or more, in the page and in `set-passphrase`.
- **Stronger passwords:** 10 characters or more (was 8); common passwords, runs of keys or digits and passwords containing the username are refused. Passwords already set keep working.
- **Sign-in throttling no longer rests on the client address alone.** Ten wrong passwords for one username from any addresses in an hour slow that username down to one attempt every 15 seconds (nobody is locked out); an IPv6 /64 counts as one address; the per-address lock is 100 (was 30), so a VPN or a lab that shares one address is not locked out by one person. Failed sign-ins, wrong sign-up passphrases and wrong access tokens are written to the server log with the username and address.
- **`compose.proxy.yaml` trusts only the proxy** (`--forwarded-allow-ips` from `SB_PROXY_NETS`, default `172.16.0.0/12`) instead of every sender: with a proxy that appends to `X-Forwarded-For`, a client could choose its own address and get around the throttling. The app takes the right-most address that is not the proxy. `shelfblazer run` warns when it is started with `*`.
- **Files of hidden records could be read by changing the letter case of the address** on a case-insensitive disk (macOS, Windows, Docker Desktop on a Mac). The check now ignores case.
- **Deactivating an account** also ends its sessions and drops its set-password links, so reactivating it does not bring an old cookie back; a set-password link does not work for a deactivated or waiting account.
- **Set-password links** last 4 hours (was 24), and the server's access log shows `/reset/…` without the secret.
- **Uploads:** macro documents (`.docm .xlsm .pptm …`), disk images (`.iso .img .vhd`), `.chm .url .msix .appx .jnlp .mht .mhtml .svgz .xsl` and other files that run code when opened are refused, as programs and scripts already were.
- **Text in records is declared untrusted to the AI assistant:** in the server instructions, in the description of `search_records`, `get_record` and `check_record`, and as `text_note` in what `get_record` returns. This lowers the risk that an instruction planted in a record is followed; it cannot remove it. The Assistant page tells members to keep their AI program asking before it saves.
- Sign-up is closed while the read-only maintenance mode is on. Pages no longer receive the password hash and session list of the signed-in account.

### Changed
- `erase-user` says that what the person typed and the files they attached stay in the history and in the backups. The README says what "hidden" means and that the backup remote needs the protection of the server.

### Upgrading
- **Proxy:** copy the new `deploy/compose.proxy.yaml` to the server and restart. If the app then sees every person as the same address (the log's "failed sign-in" lines show the Docker gateway), set `SB_PROXY_NETS` in `.env` to the compose network's gateway (`docker network inspect <project>_default`). Check that nginx sends `X-Forwarded-For` (overwriting it is still right), and keep `/reset/` out of nginx's access log (deploy/README.md).
- **Sign-up:** accounts made by the sign-up page from now on wait for approval. Accounts that exist keep working.

## [0.4.7] - 2026-12-09

### Added
- **For contributors:** the README says how to send a pull request, how it is taken in (the public repository is a copy made at each release) and how contributors are credited.

### Changed
- **README pictures:** a search result highlighted with the arrow keys (day and night), and the other images made from several hundred made-up records.

## [0.4.6] - 2026-12-07

### Added
- **For contributors:** `run_tests.py --changed` runs only the tests your changes call for, and `--since REF` also counts commits.

### Changed
- **Fewer buttons on the lists.** Above a list there are now *+ New*, the search box, the owner filter (*All owners*, without a label) and a **⋯** button beside it. On a phone, or in a narrow window, the filter has a line of its own under the search box, on the right, with the key hints to its left. *Select to edit or export*, *Import from a file…* (was *Import…*) and the table or cards switch are under **⋯**.
- **No more *fuzzy* and *archived* boxes**, on the lists and on the search page. Close spellings are still added when few records match; a line says so, with *Exact only*. Archived records are still left out; a line under the results says how many there are, with *Show*.
- **Sequence search** is offered when you paste 10 bases or more (*Search sequences instead*), or starts from *Search by sequence* under **⋯**.
- **Selection bar:** *Edit…*, *Export…* and a close button. *Clear* and *Done* became that one button.
- **New record page:** one block of advice above the form. The AI assistant comes first, then, by hand: check that it is not there already, and import a spreadsheet file for many (that line was under the *Save* button).
- **Search page:** no *Home* heading and no column titles; a type's name opens its list; the total shows only when several types match.

## [0.4.5] - 2026-12-06

### Added
- **A Search entry** with a magnifier at the top of the menu, above Scan. On phones, a grey magnifier button sits in the header between Scan and the menu button, in the same place on every page; on Home it puts the cursor in the search box.
- **Keys in the search results.** On Home and in the lists, ↓ and ↑ highlight a result without leaving the search box, Option+↓ and Option+↑ (Alt on Windows and Linux) jump to the next or previous type, Enter opens it, Command+Enter (Ctrl) opens it in a new tab, Option+Enter copies its link and Esc takes the highlight away. A line above the results shows the keys that fit. With nothing highlighted, Enter works as before (a full ID or a scanned code opens the entry). The Help page lists the keys.
- **Copy link buttons** on every result, in the lists and on each record page, for everybody. They put the ID, a link and the name on the clipboard, as Markdown; editors that show formatted text, such as Confluence and Word, get a real link. This is the way to bring a record into a note.
- **Copy format** on the account page: link and name (the default), link only, ID and name, or ID only. It is kept with the account, so it follows the person to every browser and device.

### Changed
- Search results on Home follow the order of the menu: the lab's types, then *My collection*, then other people's collections. Before, the order was the order the types were created in.

### Fixed
- `deploy/backup-archive.sh` failed with "the git bundle does not verify" when started outside a git repository, as cron and a forced ssh command do. Copy the new script to the server.
- `deploy/pull-archive.sh` could report an archive as `0 KB` in `last-archive` on a network file system. It now reports the file's length.

### Upgrading
- No change to records, type definitions or accounts.
- Copy `deploy/backup-archive.sh` and `deploy/pull-archive.sh` again to the places that run them (see the Fixed notes above).

## [0.4.4] - 2026-12-02

### Changed
- Someone else's personal ID is labelled with the owner's initials, `PL-P3[AG]`, instead of the full name, which is shown on hover. People who share initials get a longer form (`AGr`), or the full name if that is the same too.
- The mark of a personal ID is a soft tint instead of a dashed outline.
- Personal IDs in notes are marked too.
- A simpler browser tab icon: the items on the shelf in one colour, dark or white to follow the browser's day or night setting.

### Fixed
- The browser tab icon could not follow day and night: the security policy blocked the style inside it.

### Upgrading
- No change to records, type definitions or accounts.

## [0.4.3] - 2026-12-02

### Added
- **A warning for personal items of a type the group wants in the lab collection:** `personal_warning` in `config/checks/<type>.yaml` is shown on the new-record form when My collection is chosen, in *Check before saving*, in the import preview, and an assistant asks the person before it creates the record. It never blocks. The Help page also says to link to what the lab already has instead of making a copy.
- `deploy/README.md`: how to run several groups on one server (one instance each, with its own port and host name); `compose.proxy.yaml` takes `SB_PORT` for that (8000 by default, as before).

### Fixed
- A display name containing `<` or `&` was put unescaped into pages where it labels someone else's personal ID (`ST-P3[name]`).
- **Scanning:** a barcode holding the reference and the lot in one text, as on New England Biolabs labels (`R3189S 1033921025122712`), is read as the reference `R3189S`, so it finds the entry. A code that does not look like a product code no longer ends in a page without choices: a new entry (without the code) or adding it to an existing one is still offered.

### Changed
- **Personal IDs stand out:** `PL-P3` has a dashed outline and a person icon wherever it is shown, the record picker included, and says whose it is on hover, so it is not read as the lab's `PL-3`.
- **The AI assistant endpoint is on by default.** People can connect their own Claude Code without an administrator doing anything; nobody gets in until they create a token with their password. `SHELFBLAZER_MCP=0` switches it off (`SHELFBLAZER_MCP=1` is no longer needed).
- *AI assistant* page: the install step now says how to check for the `claude` command and how to install it (the Claude desktop app does not add it), with what to do if it is still not found.
- README: rewritten around the design choices (items filed by ID, files and git, filing through the assistant, collections, owner-only editing), with the icon and day and night screenshots, a pointer to the roadmap, and a Development section on how the code is organised and how to add a feature with an agent; reference sections are folded.
- `CLAUDE.md`, the rules a coding agent follows in this repository, is now part of the release.
- New app icon (items and a lab bottle on a shelf): home-screen icons use the day version, and the browser-tab icon switches to a night version in dark mode. The home-screen icon has its own maskable version.

### Upgrading
- No change to records, type definitions or accounts. The assistant endpoint (`/mcp`) and the *Connect AI assistant* menu entry now appear unless the server runs with `SHELFBLAZER_MCP=0`: set it if your group does not want records read through people's AI accounts.

## [0.4.2] - 2026-11-30

### Added
- **Read-only maintenance mode** for administrators (Users page, or `shelfblazer maintenance on "message"` / `off`): everyone else can search and read and sees the message on every page; the forms (new, edit, import, bulk, move, scan link) show it instead of opening, so nothing typed is lost, and every change, the AI assistant's included, is refused by the store. Administrators work normally. The switch is a file in `instance/`, not in the data repository.
- **Lists of IDs in a list's search:** numbers separated by commas or spaces and ranges (`1, 3-5`, `1 3..5`) show exactly those entries of the list's type and collection, in ID order; full IDs work too (`ST-1, ST-3..ST-5`, `ST-3..5`, a former prefix included). The home search takes full IDs and ranges of any type (`ST-1, PL-3..PL-5`). A single number or ID searches as before.
- **App icon:** five tubes on a shelf, used as the browser tab icon and, with a web app manifest, as the home-screen icon on phones (iPhone and iPad *Add to Home Screen*, Android *Install app*). The page opens full screen, without the browser bars, and is labelled *ShelfBlazer*.
- `deploy/backup-archive.sh` can write the encrypted archive to stdout (`DEST` `-`), and the new `deploy/pull-archive.sh` fetches it over ssh from another machine, keeps it under a dated name and applies the retention. The server then stores nothing and holds no credentials for the backup machine.

### Changed
- **Scanning keeps the reference, not the lot.** A catalog number that ends with the pack size, as Sigma-Aldrich prints it (`A8626-1G`), is read as its product number (`A8626`): a package of another size opens the same entry (also one that still carries `A8626-1G`), a new entry gets the product number, and adding it to an entry replaces the sized code. A GS1 code holding only a lot and a serial (on some tip boxes) is shown as the lot and never ticked or filled in; a plain code equal to the lot of a GS1 code on the same label is shown as that lot; codes longer than 20 characters are no longer ticked. The product number of an HIBC code is kept (`+EGBD6550909/$$…` gives `655090`), so it finds an entry by its REF; GS1 element 91 counts only when there is no GTIN.
- **The entry tells the reference from the lot**, whoever made the product. When codes are added to an existing entry (from a scan, or with *Scan* in its form), a code the entry already holds in a text field (catalog or seller ref., barcodes) is ticked as a product code, one in a field named lot or batch is shown as the lot, and once one code of the label is on the entry, the codes it lacks are shown as probably the lot and left unticked.
- Phones and tablets no longer show the line suggesting the AI assistant on the new-record form, and the assistant's page says there that the setup needs a computer (it runs in Claude Code). The menu entry and the Help page are the same everywhere.

### Upgrading
- No change to records, type definitions or accounts. Rebuild or pull the image (it adds the app icon files). The maintenance mode is off until an administrator switches it on.

## [0.4.1] - 2026-11-26

### Added
- **License:** ShelfBlazer is released under the GNU Affero General Public License, version 3 or later (`LICENSE`, and `license` in both `pyproject.toml` files).
- `deploy/backup-archive.sh` can send the encrypted archive to a remote `user@host:path` with rsync over ssh (retention applied there too, nothing but rsync needed on the remote side), so the server needs no space for the archives.
- Types page: *Record picture* in the type settings chooses the File field whose first image is the record's picture (no more hand-editing `thumbnail` in the type file). Hiding that field clears the setting.
- File fields can be limited to pictures (*pictures only* on the Types page, `pictures_only: true` in the type file): other files are refused on upload, and the file chooser offers images.
- MCP `get_picture` returns a record's picture (the type's `thumbnail` field) as an image the assistant can look at; `get_record` names it. Read only, same visibility as the record.

### Changed
- README: a new opening (what ShelfBlazer is, six things to know, the quick start first), the AI assistant, checks and Help page at the top of *What it does*, and a License section.

## [0.4.0] - 2026-11-26

### Added
- **The AI assistant is easy to find and to set up** (when the MCP endpoint is on): *Connect AI assistant* in the menu, next to Help (*AI assistant* once the person has a token), and a line on the new-record form open the account page's *AI assistant* tab. It says in plain words what the assistant does and walks through the setup in four numbered steps (install Claude Code, create a token, connect with two copyable commands, try it), lists the person's tokens, and opens on the connect step right after a token is made. The connect command uses `--scope user`, so the assistant works in every folder. The Help page keeps a short section with a button to that tab.
- **The account page has tabs**: General (display, own collection), AI assistant and Password.
- **MCP `search_records` answers questions about field values**: conditions on fields (`where`: empty, not empty, contains, equal, before/after for numbers and dates, including when a record was created or changed), chosen field values with each result (`fields`), sequence search with mismatches, sorting (`sort`), and counts per value (`group_by`), so an agent can answer "how many strains have no plasmid" in one call. Hidden fields and records stay out of conditions, values and counts.
- Account page: *Copy* buttons for a new access token and the two connect commands, and a clearly visible text selection.
- **Help page** (*Help*, above your name in the sidebar): what to know first (search before you add, who can change what, IDs, archiving), then how to find, add, link, import and export records, with its own section for personal collections, scanning and the MCP endpoint where those are switched on. Examples come from the instance's own types. The lab's own section, shown right after the summary under the title of its first heading, is `config/help.md` in the data repository; administrators edit it on *Admin → Help text* (one commit per save, with a preview). Small *Help* links on the new-record form, the *only the creator can edit* note, *My collection* lists, the move, import and scan pages jump to the matching section.
- **MCP endpoint (off unless `SHELFBLAZER_MCP=1`)**: `/mcp` lets a person's own Claude Code search, create, update, archive and import records as that person, with member rights even for administrators. Personal access tokens on the account page (name, expiry, created with the password, shown once and pasted at a hidden prompt so it never enters the shell history, stored hashed, revoked with the account and on any password change; wrong tokens throttled on their own budget, never locking a valid token or a sign-in). Tools: `list_types`, `search_records`, `get_record`, `check_record`, `create_record`, `update_record`, `archive_record`, `restore_record`, `import_table`, `undo_import`; resources `conventions://<type>` and `schema://<type>`. Commits made this way say "(via MCP)". Needs the `mcp` Python package. Not meant to be switched on for a group before the authentication review.
- Check before saving: when a new or edited record looks like a duplicate of one you can see (same name by default; what counts as "the same" can be set per type in `config/checks/<type>.yaml` in the data repository), the form shows the records and lets you save anyway. The same file can give suggested fixes (a button fills the field) and warnings about conventions, such as a linked record named in a name but not linked.

### Changed
- The shared text no longer names one group's types or history: example IDs and formula examples come from the instance's own types, the assistant's instructions and tool descriptions are generic (a group's own rules stay in `config/checks/<type>.yaml`), and the keeper imported from a previous system is shown under the label of its field in the type definition ("Previous owner" when the type has none). A test renders every main page for a made-up instance to keep it so.

### Upgrading
- **No change to existing records or type definitions.**
- Every type now gets the same-name check, so a form can show the *Check before saving* panel for names that already exist (archived records included). It only asks once; nothing is blocked. To refine or silence it, add `config/checks/<type>.yaml` to the data repository (README, "Checks before saving"); a file with a mistake is reported on the Types page and ignored.
- The import preview also shows these findings per row (it did only exact-name warnings before).
- Nothing to do for the Help page. To give it a lab section, write `config/help.md` (or use *Admin → Help text*); the record "how to use" document it replaces can be archived.
- The MCP endpoint is off unless `SHELFBLAZER_MCP=1`, and needs the `mcp` Python package: run `pip install -e packages -e app` again (or rebuild the image).
- Access tokens are kept with the accounts in `users.json` (a `tokens` list per person, hashes only). Going back to 0.3 is safe: 0.3 ignores the list and keeps it when it saves the file.
- No data-repository tag or backup is needed beyond the usual ones: records and type definitions do not change.
- **Types without an `icon` or `color` no longer borrow defaults from the code** (the table for the first instance's type names is gone): such a type gets a colour derived from its name and a box icon, and types not placed on the Types page follow alphabetically. An instance that relied on those defaults sets `icon` and `color` in its type definitions and saves its menu order (Types page) before upgrading, or its types change colour and order.

## [0.3.0] - 2026-11-25

### Added
- **Personal collections.** A type can let each person keep their own items beside the lab collection (`permissions.personal`: `off`, `all`, `admin`; off by default). Personal items use the type's fields and rules. Each person counts their own from 1 (`ST-P3`); someone else's shows as `ST-P3[Alice A]`, and the file name, links and addresses carry the owner (`ST-P3~U7F3K2QA`). The sidebar, lists, new-record form, search, Home, scan, export and import know the two collections. *Visible to others* (Me page, per type, on by default) hides a person's items from other people's lists, search and links; administrators still see them. A lab record cannot link to a personal item, and a personal item cannot link to another person's.
- **Move to the lab collection:** one page with what will happen and the button (also for several items). The personal items a moved item links to come along, or are linked to a matching lab item (a first page asks only when there is a look-alike). The old ID keeps opening the record, and *Undo* is available to administrators.
- `shelfblazer move-to-personal <username> <IDs> [--from FILE] [--yes]`: moves a person's own lab records into their personal collection (preview without `--yes`).
- `shelfblazer erase-user` refuses while the person still has personal items (archived ones count); `--leave-personal` erases anyway.
- Import from CSV/TSV is open to everyone who may add records of a type, not only administrators: *Import…* beside *+ New* on list pages (and a link from the new-record form), into the lab collection or one's own. A row with an ID updates that record only if the person could edit it by hand. The import page moves to `/t/<type>/import` (the old administrator address redirects).
- Scan: when no record carries a code, it can be added to an existing entry (the same product in a new package). Choose the entry with the usual search, tick the codes to keep (lot numbers and unsure codes start unticked when a product code is present), save: one commit, and the next scan opens that entry. Only for entries the person may edit.
- The import page offers an empty template file with the type's column titles.
- Strain lists wrap long storage text onto several lines; the sidebar puts Scan under the product name and aligns its entries on the left.

### Upgrading
- **No change to existing records or type definitions.** Personal collections are off until an administrator sets `permissions.personal` on a type, and nothing else changes until someone creates a personal item.
- **No way back to 0.2 once a personal item exists:** 0.2 does not know IDs such as `ST-P3` or the owner in a file name (`ST-P3~U7F3K2QA.md`). Before deploying 0.3, tag the data repository (`git tag before-0.3`) and keep a backup of the instance folder, so 0.2 can be restored.
- `config/counters.yaml` gets one counter per person and type (`strain.P.<user ID>`) when they create their first personal item.
- To give a person their own stock after the upgrade: enable personal collections for the type, preview with `shelfblazer move-to-personal <username> <IDs>`, then repeat with `--yes`.

## [0.2.1] - 2026-11-18

### Added
- Edit form: a Scan button beside each of a type's scan fields adds the codes the camera reads to that field. GS1 codes are cut to their product part (no lot or expiry); when a label carries several codes, they are listed with what each one is and the product codes ticked.

### Changed
- Phones: Scan is a button next to the menu button on every page (no longer in the menu or under the Home search); the phone menu signs out with the same icon as the sidebar.
- Home tiles: in Day the hover edge and the New (+) border take the type colour; Night keeps the grey edge.
- Cards: select fields show as chips beside the ID without their label, other fields on one line each, and the picture fills the right third of the card. On the record page the picture sits beside the fields (above them on phones).
- Files are added on the edit page only; the record page lists attached files (with "remove") and hides empty file fields.
- Sign-in page: the account help is on two lines.

### Upgrading
- No change to the record or type-definition format.

## [0.2.0] - 2026-11-18

### Added
- Record picture (optional, per type with `thumbnail`): the first image of a File field shows on the record page and as a cover on the cards; photos are shrunk in the browser before upload.
- Barcode scanning (optional, per type with `scan_fields`): the camera or a USB reader finds a product by the codes it carries, decoded in the browser; unknown codes offer to add the product with the code filled in. The security policy allows `'wasm-unsafe-eval'` for the bundled decoder.
- `run_tests.py`: runs both test suites with one process per test file, several at a time (about four times faster on 8 cores).

### Changed
- New Home page: a large live search (no Search button), the types as tiles capped at four per row with a New button and the archived count, and Recent activity as a timeline of the last 7 events grouped by day, with record names.
- Phone menu: a full-screen layer with its own top bar and close button, larger rows, a "Sign out" text button and the version at the bottom. Scan appears in the desktop sidebar, under the Home search on phones and at the top of the phone menu.
- Site name and page titles: one consistent size (16px), the title never larger than the name.
- Internal: the web app and the record store are split into smaller modules (no change in behaviour); the tests share their fixtures.

### Upgrading
- No change to the record or type-definition format. `scan_fields` and `thumbnail` are new, optional type settings.
- The security policy now allows `'wasm-unsafe-eval'` (the barcode decoder runs as WebAssembly). If a reverse proxy sets its own Content-Security-Policy, add it there too.

## [0.1.1] - 2026-11-18

### Added
- Import records from a CSV, TSV or semicolon-separated file (administrators, from the type page): choose what each column is, check every row, then import as one commit with Undo. Rows with an ID update existing records, rows without one create new ones; blank cells leave fields as they are; one bad row stops the whole import.
- `deploy/backup-archive.sh` and `deploy/restore-archive.sh`: a daily public-key-encrypted archive of the accounts, the git history and every attached file, with 30-day plus monthly retention, and a tested restore.
- `deploy/backup-push.sh`: pushes the data repository to a backup remote within a minute of any change, and keeps Git LFS uploads within a size budget (commits still go up, attachments wait).

### Changed
- The version number sits at the right of the name in the sidebar header (it was at the foot of the bar).
- Record pages (and old versions of a record) show a quiet "‹ Plasmids" link back to the list above the title, instead of the type pill.

## [0.1.0] - 2026-11-17

First release.

### Features
- Git-backed record store: one Markdown file per record, one commit per change, history and undo.
- Accounts with roles, creator-or-admin editing rule, one-time set-password links, login throttling, user administration.
- Global search (typo tolerant, jump by ID), generated list, record and form pages, filters, sorting, back-links between records.
- Reference picker, bulk edit with preview and undo, file upload (25 MB per file, stored in Git LFS), calculated fields.
- Type administration (types, fields, options, colours, list columns) and per-type read, create and edit permissions.
- `shelfblazer init-data --empty` starts a new instance with one starter type and an `admin` account; `init-data --from DIR` starts from an import folder.
- Day, Night and Auto appearance, per-type colours, sidebar menu, phone layout.
- Records changed outside the app are picked up without a restart; option changes are saved as one commit.

### Upgrading
Nothing to do (first release).
