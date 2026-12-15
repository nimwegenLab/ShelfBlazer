<div align="center">

<img src="app/shelfblazer_app/static/app-icon/logo.svg" alt="" width="128" height="128">

# ShelfBlazer

### Your shelves in your pocket: backed by git, filed by AI, checked by rules.

![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Self-hosted](https://img.shields.io/badge/self--hosted-Docker-2e5fb8)
![MCP server](https://img.shields.io/badge/MCP-server-purple)

[Why ShelfBlazer](#why-shelfblazer) · [Is it for you?](#is-it-for-you) · [Quick start](#quick-start-docker) · [What it does](#what-it-does) · [AI assistant](#connecting-an-ai-assistant-mcp) · [Design](docs/design.md) · [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-night.png">
    <img src="docs/images/home-day.png" alt="ShelfBlazer home page: search, shared and personal collections by type, recent activity" width="900">
  </picture>
</p>
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-night.png">
    <img src="docs/images/results-day.png" alt="Search results grouped by type, one entry highlighted with the arrow keys, and the keys that open it or copy its link" width="900">
  </picture>
</p>
<p align="center">
  <img src="docs/images/phones.png" alt="ShelfBlazer on a phone: home, a list of strains by night, and a record" width="760">
</p>

ShelfBlazer keeps track of what a lab or a small team has on its shelves: strains, reagents, samples, tools, you name it. You host it yourself.

Experience taught us that the hard part of a shared inventory is keeping it **tidy**: similar things named the same way, no second entry for what is
already there, nobody's records quietly overwritten. ShelfBlazer is built around that, with a few firm choices.

## Why ShelfBlazer

1. **The ID is the address. No virtual storage.** Write the ID on the tube, box or bottle and shelve it in ID order. That's it: no on-screen freezers to keep in step with the real ones. For things that shouldn't be shelved by number, a type can get a simple storage field: the exception, not the rule.
2. **Plain files, full history.** Every record is a small text file in a git repository: no database, no lock-in. Each change is kept under the name of whoever made it, nothing is ever deleted, and a backup is a `git push`.
3. **Just tell the assistant.** *"Add these twenty samples from my table."* Your own Claude Code (or any MCP client) fills in the fields, follows your group's naming habits, spots duplicates and asks when in doubt. It's the way we recommend. Filling in the form by hand works too, with the same warnings before you save.
4. **Browse at your desk or at the bench.** Typo-friendly search you can drive from the keyboard, and a one-key copy of a record's link for your notes. Follow links from one record to the next, and back (a strain to its plasmid, a sample to its strain). Optionally, barcodes: scan a label to jump to its entry, or to start a new one with the code already filled in.
5. **Shared by default, personal when you need it.** Everything goes to the group's collection. Where it makes sense, people can also keep items of their own, and share them when they're ready.
6. **Your entries stay yours.** Everyone can read them; only you (or an admin) can change them, unless your group decides otherwise.

## Is it for you?

| A good fit if | Look elsewhere if |
|---|---|
| You are a small or medium team sharing an inventory (up to several thousand records) | You have tens of thousands of records, or more |
| You are happy to shelve things by ID and skip the bookkeeping | You need freezer maps, rack layouts or well-by-well tracking |
| You want to host it yourself and keep your data as plain files | You want a hosted service with single sign-on |

## Quick start (Docker)

Needs Docker with Compose. From a clone of this repository:

```bash
docker build -t shelfblazer:dev .
mkdir home                                  # the runtime home: records and accounts live here, on the host

# a helper that runs any shelfblazer command in a container, as you, on ./home
sb() { docker run --rm -it --user "$(id -u):$(id -g)" -v "$PWD/home:/srv/shelfblazer" shelfblazer:dev shelfblazer "$@"; }

sb init-data --empty                        # a new instance: one starter type (Item), no records, and an `admin` account
sb set-password admin                       # asks for the administrator's password
sb set-passphrase                           # optional: lets people sign up

SB_TAG=dev SB_HOME="$PWD/home" SB_UID="$(id -u)" SB_GID="$(id -g)" docker compose -f deploy/compose.yaml up -d
```

Open <http://localhost:8000> and sign in as `admin`, then use the Types page to change the starter type or add your own.
This serves plain HTTP, which is fine on your own machine; for anything shared, put a TLS proxy in front (see [deploy/README.md](deploy/README.md)).
People can connect their own AI assistant right away ([Connecting an AI assistant](#connecting-an-ai-assistant-mcp)); start the server with `SHELFBLAZER_MCP=0` to switch that off.

**Starting from existing data.** Instead of `sb init-data --empty`, `init-data --from DIR` builds the repository from a folder in the import format: `config/` (the type definitions,
`config/types/<type>.yaml`, see Type definitions), `data/` (one file per record, `data/<type>/<ID>.md`), and optionally `users_stubs.yaml` (accounts without passwords).
Mount the folder into the helper (add `-v "$PWD/import:/import:ro"` to its `docker run`) and pass `--from /import`.
The file formats are described in section 4 of the design document. Any system can be migrated by writing such a folder; `init-data --from` also writes the accounts and user IDs.
Accounts created without a password get a one-time set-password link from an administrator on the Users page.

## What it does

| Feature | What you get |
|---|---|
| **Search and lists** | Per type: live search with typo tolerance, ID ranges (`AB-1, AB-3..AB-5`), sequence search where switched on, filters, sortable columns, table or cards |
| **Keys and notes** | Move through search results with ↓ ↑ and Enter, and put a record's link and name on the clipboard with one key, ready to paste into your notes (Markdown, or a real link in Confluence or Word). You choose the form on your account page |
| **Records** | Fields, notes, files, picture, what links here, and the full history |
| **AI assistant** (optional) | Search, add, edit, archive and import through your own Claude Code, as yourself. [Setup](#connecting-an-ai-assistant-mcp) |
| **Checks before saving** | Possible duplicates and your group's naming conventions, with suggested fixes. [Rules](#checks-before-saving) |
| **Booking** (optional, per type) | People book a shared item (a device, a room, a bench) in steps of 15 minutes, on a week page; nobody can book a time that is taken. [How](#booking) |
| **Barcode scanning** (optional) | Camera or USB reader; the picture is decoded in the browser and never leaves the device |
| **Import, bulk edit, export** | CSV/TSV import with a preview, one commit with Undo; bulk edit; tab-separated export |
| **Administration** | Types page, users page, read-only maintenance mode, a [help page](#help-page) your group can extend |
| **Look** | A colour per type or a classic look; day, night or automatic |

A feature you need is missing? Check the [roadmap](ROADMAP.md), or [build it with your coding agent](#development).

<details>
<summary><b>Lists, records and forms</b> in detail</summary>

- **Lists** per type: live search with typo tolerance (an exact ID jumps to the record; a list of IDs and ranges, `1, 3-5` or `AB-1, AB-3..AB-5`, shows exactly those), an owner filter, sortable columns, table or cards. Archived records are left out, and a line under the results says how many can be shown. Selecting rows, importing and the view are in the list's *⋯* menu. Sort and view are remembered per browser.
- **Home:** the types as tiles and recent activity, read from the git history. Its search takes full IDs and ranges of any type (`AB-1, CD-3..CD-5`).
- **Keys and copying:** in the results of Home and of the lists, ↓ and ↑ highlight a result while the focus stays in the search box, Option+↓ and Option+↑ jump between types, Enter opens (Command+Enter in a new tab), Option+Enter copies the link, Esc lets go (the Help page has the full list). Every result and every record also has a *Copy link* button; each person chooses on the account page whether it copies link and name, link only, ID and name, or ID only. Results follow the order of the menu.
- **Record pages:** fields, notes (a safe Markdown subset; record IDs become links), files, what links here, and the history. Each history entry opens the record as that commit saved it.
- **Forms:** reference picker for links, Save and add another, new choice options and storage places typed in place (saved with the record, in the same commit, only if the record is valid).
- **Item types are yours:** fields, choices, links between records, calculated fields, colours, icons and permissions, all edited on the Types page. Nothing is tied to one kind of item.
- **A place is a line of text, not a map:** a record says what you have and where it is (`Box 2 Well G3`); there are no freezers, racks or well grids to maintain. Barcode scanning is optional, per type.
- **Archive, never delete.** An archived record is visible only to its owner and administrators. Git keeps every version.
- **Types page** (administrators): create types, add and change fields, options, list columns, colour, icon, permissions, menu order. Each change is one commit.
- **Users page** (administrators): accounts, roles, set-password links, each person's entries, the sign-up passphrase, and the **maintenance mode**: read-only for everyone but administrators, with a message shown on every page (see Maintenance commands).
- **Look:** *Spectrum* (a colour per type) or *Classic*, and Auto / Day / Night. `app/tests/test_look.py` checks the contrast of every colour pair.

</details>

<details>
<summary><b>Import, bulk edit and export</b> in detail</summary>

- **Import from CSV/TSV** (*Import from a file…* in the *⋯* menu of a list, for anyone who may add records of the type; into the lab collection or into one's own). A row with an ID updates that record only if the person could edit it by hand. Upload a file with a header line, say what each column is (titles that match a field are chosen for you), see every row checked with the form's rules, then import it as one commit with Undo. A row with an ID updates that record, a row without one creates a new record; a blank cell leaves the field as it is; one bad row stops the whole import. Up to 5,000 rows and 1 MB per file; Excel files are saved as CSV or TSV first (the import page offers an empty template with the type's column titles). Person fields take a user name or ID.
- **Bulk edit** (one commit, with Undo) and **export** to a tab-separated file, after *Select to edit or export* in the list's *⋯* menu.

</details>

<details>
<summary><b>Personal collections</b> in detail</summary>

- **Personal collections** (optional, per type: `permissions.personal`). Besides the lab collection, each person can keep their own items of a type, with the same fields and rules and their own part of the sidebar. A personal item has an ID such as `ST-P3`, and each person counts from 1: yours is `ST-P3`, someone else's shows as `ST-P3[Alice A]`. Items move to the lab collection (one page that says what will happen; the personal items they link to come along, or are linked to a matching lab item), never back. Only the owner and administrators edit a personal item. Each person chooses per type whether the others can see their items (*Visible to others* on the Me page, on by default). A lab record cannot link to a personal item. Types are still managed by administrators only. An administrator can move someone's own lab records into their collection with `move-to-personal`.

</details>

<details id="booking">
<summary><b>Booking</b> in detail</summary>

- **Switch it on** for a type on its Types page (*Booking*): the longest booking in hours (up to 336, which is 14 days; bookings of one person that touch count as one, so two in a row cannot get round it), how many days ahead people may book, and who may book (everyone who can see the type, or administrators only). In the type's file it is `"bookable": {"max_hours": 24, "days_ahead": 30, "who": "all"}`; each key is optional. Nothing in the code names a kind of item: any type can be bookable.
- **To book,** open a record of that type and choose **Book**. A click or a drag on a free time (a drag may go on into the next days) opens a small window with *From*, *To* and a note (in your own colour while you pick; each person has one colour on every page, and a line above the calendar names the people and their colours); the form under the week does the same. The window says in red when the item is already booked at that time, and then does not let the booking be sent. The week is a table with a row for every 15 minutes and a column for every day (07:00 to 20:00, or the whole day); a booking is a cell that says who has the time. Type *From* and *To*, press **Book**; or click a free quarter of an hour (an hour is filled in) or drag over several to fill them in (a small script; without it, type them). **One day** shows a single day, easier on a phone. A booking may run over midnight and over several days. A time that is taken is refused (back to back is fine), and a booking cannot start in the past.
- **My bookings** (in the menu) is a calendar of one's own bookings over all items, each item in its own colour; bookings at the same time stand side by side. To book from there, click a free time (or drag over several) and choose the item in a small window. The list of those still to come is below it.
- **To cancel,** use *Cancel* in the small window, or beside the booking in the lists, until it has ended. The person who booked and administrators can cancel. A cancelled booking stays in the file, marked as cancelled.
- **Administrators can block a time** (maintenance, say): the longest booking and the days ahead do not apply to a block, and nobody can book it.
- **To change a booking,** click your entry on the calendar: a small window beside it has *From*, *To* and a cancel button (**Change** in the lists opens a page that also has the note). Move it or make it longer or shorter under the same rules as a new booking. A booking that has begun keeps its start. In the list of a bookable type, choosing an item opens its calendar; the **Details** tab has the rest.
- **Who sees what:** everyone who can see a record sees who booked it. An archived record takes no new bookings, and its bookings are hidden from people who cannot see it. Only lab records can be booked, not records in a personal collection.
- **Where it is stored:** `bookings/<ID>/<year-month>.json` in the data repository, next to `data/` and `config/`; one git commit per booking and per cancellation, under the person's user ID. Back up the whole repository, not only `data/` and `config/`.
- **The lab's time:** times are the lab's wall-clock time. Set `SHELFBLAZER_TZ` (for example `Europe/Zurich`, a name from the tz database) if the server's clock is not the lab's; a server often runs on UTC. In the container set `SB_TZ` in `.env`. On the night the clocks change, a booking over that night can be an hour longer or shorter than it looks.
- **Not in version 1:** repeating bookings, e-mails or reminders, quotas, approval, a calendar feed, assistant tools.

</details>

<details>
<summary><b>Barcode scanning and record pictures</b> in detail</summary>

- **Barcode scanning** (optional, per type with `scan_fields`): the *Scan* button (in the sidebar, or next to the menu button on phones) reads a code with the camera, decoded **in the browser** (the picture never leaves the device). One record carrying the code opens; several are listed; none offers *Add as <type>* with the code filled in, or to add the code to an entry that is already there (search for it, tick the codes to keep: lot numbers are never ticked; only for entries the person may edit). For an entry that is already there, its own fields tell a REF from a lot for any maker: a code it holds in a text field (a catalog or seller ref.) is the product, one in a field named lot or batch is the lot, and once one code of the label is on the entry, the codes it does not carry are taken for lots; the form's *Scan* button does the same with the fields of the entry being edited. A USB or Bluetooth reader typing into the home search works the same way. On the edit form, a *Scan* button beside each scan field adds the codes it reads to that field, keeping only the product part of a GS1 code; when a label carries several codes, it lists them with the product codes ticked and says which are lot numbers. Codes are compared ignoring case, spaces, dots, hyphens and slashes, and the UPC, EAN-13 and 14-digit forms of one product match; from GS1 codes only the product part counts (GTIN, elements 240 and 91, the last only without a GTIN), never the lot or expiry, and a GS1 code holding only a lot or serial is shown as the lot; from HIBC codes, the product number. A catalog number ending with the pack size (Sigma-Aldrich: `A8626-1G`) is kept as its product number (`A8626`), so that a package of another size finds the same entry; adding the product number to an entry replaces the sized code there. The camera needs HTTPS (or localhost). The decoder is zxing-wasm 2.2.4 (MIT; its compiled zxing-cpp engine is Apache-2.0), served from `static/vendor/zxing/` with its licences, which is why the security policy allows `'wasm-unsafe-eval'`.
- **Record picture** (optional, per type with `thumbnail`, chosen as *Record picture* on the Types page): the first image in the chosen File field (jpg, png, webp, gif or avif) shows beside the fields on the record page (above them on phones) and as the right third of each card. Photos are shrunk in the browser to at most 1000 px (JPEG) before upload, so a 4 MB phone photo becomes about 100 KB; formats the browser cannot decode (HEIC on a desktop) are uploaded unchanged and stay plain file links. To replace the picture, remove the old file first.

</details>

## Connecting an AI assistant (MCP)

The app also serves the Model Context Protocol at `/mcp` (unless the server runs with `SHELFBLAZER_MCP=0`), so your own [Claude Code](https://claude.com/claude-code) (or another MCP client) can search, create, edit and archive records **as you, with your rights**.
1. Open *AI assistant* (in the menu above Help, or the account page's tab `/me/assistant`) and follow its steps: give the token a name (the computer), confirm with your password, and copy it: it is shown once.
2. Connect, in two commands (the account page shows them): `read -rs SBT` (paste the token at the hidden prompt), then `claude mcp add --transport http shelfblazer https://<your server>/mcp --header "Authorization: Bearer $SBT"; unset SBT`. The token is never typed into a command line, so it stays out of the shell history. Claude Code keeps it in its own configuration file (`~/.claude.json`): protect that file like an SSH key.
3. Ask for what you need ("add these three strains", "find the plasmids with Kan resistance"). The agent reads the group's conventions first and checks for duplicates before it saves; changes are committed under your name with "(via MCP)" in the subject, and an import can be undone.

Nobody gets in through `/mcp` until they create a token themselves. What an agent reads goes to your Claude account: keep nothing confidential in the records; a group that does not want that runs the server with `SHELFBLAZER_MCP=0`. Revoke a token on the same page; administrators' own tokens also have member rights only. Not available to agents: moving a record to the lab collection, bulk edit, files, account settings, scan, export. Details: [design document](docs/design.md), section 18.

## Checks before saving

When a record is created, edited or imported, the app looks for **possible duplicates** among the records you can see (archived ones included, marked as such) and, where the group has written rules, for **names and values that break its conventions**. Findings appear once, in a *Check before saving* panel on the form (and per row in the import preview): a duplicate links to the existing record, a suggested fix has an *Apply* button, and *Save anyway* saves. Nothing is ever blocked: a repeat can be legitimate.

Without any setup, every type reports records with the same name (compared without case, accents or repeated spaces). A group refines this per type with an optional file `config/checks/<type>.yaml` in the data repository (JSON-compatible, like the type definitions):

```json
{ "tables": {"spelling": [["(?i)\\bdh5alfa\\b", "DH5alpha"]]},
  "extract": {"background": {"field": "name", "pattern": "^(?P<value>\\S+)"}},
  "duplicate_keys": [{"label": "same background and changes", "min_filled": 2,
                      "parts": [{"extract": "background", "normalise": ["spelling", "casefold"], "required": true},
                                {"field": "genotype", "set": true}]}],
  "fields": {"name": {"fix": ["spelling"]}, "genotype": {"max_length": 120}},
  "guidance": "# Strains\n- Write the background first, then the changes." }
```

| Setting | Effect |
|---|---|
| `tables` | Named lists of `[regular expression, replacement]`, applied in order. Used to compare (`normalise`) and to suggest (`fix`) |
| `extract` | A named part of a field: the `value` group of a pattern |
| `duplicate_keys` | Two records are possible duplicates when every part of one key is equal. A part is a `field` or an `extract`, with `normalise` (your tables, or `casefold`, `accents`, `space`, `alnum`, `dna`); `set` compares words in any order; a linked-record field compares the linked IDs; `required` and `min_filled` stop a key from matching on too little |
| `fields.<key>.fix` | Tables whose result is offered as a suggested value |
| `fields.<key>.warn`, `max_length` | A warning when a pattern matches, an extract's value or a linked record's name is found in the field, or the value is long |
| `mentions.<link field>` | Records named in a field (or between square brackets) but not linked; a name spelled differently from the record's |
| `agree` | Two extracts that are both present must be equal |
| `personal_warning` | A text shown as a warning when someone adds a record of the type to their own collection (on the form once "My collection" is chosen, again in *Check before saving*, in the import preview, and to an assistant, which asks the person before it creates the record). It never blocks the person. For types the group wants in the lab collection by default |
| `guidance` | Markdown with the group's conventions, for people and for [agents](#connecting-an-ai-assistant-mcp) |

A file that cannot be read is reported on the Types page and the type falls back to the name check. Format details: `packages/shelfblazer/checks.py` and the [design document](docs/design.md), section 19.

## Help page

*Help* (above the person's name in the sidebar) explains the app to its users: finding, adding, linking, importing and exporting records, who can change what, and, where switched on, personal collections, scanning and the assistant (MCP). Examples are taken from the instance's own types. An instance adds its own section, shown right after the summary under the title of its first heading, by writing `config/help.md` in the data repository, or in the app on *Admin → Help text* (a preview, one commit per save). It is the place for what only the group knows: what each type is for, where samples are kept, who to ask.

## Reference

### Where data lives

The runtime home (`./home` above, `/srv/shelfblazer` inside the container, or `var/` when running from source) holds two folders:
- `data/`: the records, a git repository (this is what you back up or push to a backup remote). It holds `config/` (types and settings), `data/` (the records) and, once booking is used, `bookings/`.
- `instance/`: `users.json` (accounts) and `secret.key` (session signing). It holds secrets: back it up separately and encrypted, never into git.

Choose the home with `--home DIR` or `$SHELFBLAZER_HOME` (the container sets it); `--data` and `--instance` override single folders.
To push `data/` to a backup remote after every change, with a guard for the remote's LFS quota, see Backing up the data repository in [deploy/README.md](deploy/README.md).

**Attached files are stored with Git LFS:** the history holds small pointers, and records, type definitions and counters stay plain text (files are under `data/files/<ID>/`).
Everything that touches the repository needs `git-lfs` (the server, the image, a backup host); the server refuses to start without it.
`init-data` sets LFS up from the first commit (`--no-lfs` keeps files in plain git). For an existing repository use `lfs-setup`; `--rewrite-history` also converts old commits but changes their IDs, so do it before the first push.
The backup remote must accept LFS (GitHub does, within its storage quota).

### Type definitions

<details>
<summary>Settings of a type: permissions, field types, formulas</summary>

One JSON file per type, `config/types/<type>.yaml` in the data repository, edited on the Types page or by hand.
Behaviour comes from these settings, never from field names, so a new type works like the built-in ones.

```json
{ "name": "Reagent", "prefix": "RG", "color": "pink", "icon": "flask", "list_columns": ["id", "name", "supplier", "location"],
  "permissions": {"read": "all", "create": "all", "edit": "owner"},
  "fields": [{"key": "name", "label": "Name", "type": "text", "required": true},
             {"key": "supplier", "label": "Supplier", "type": "select", "options": ["Sigma", "Roth"], "addable": true},
             {"key": "location", "label": "Location", "type": "select", "source": "storage_places"}] }
```

| Setting | Effect |
|---|---|
| Type: `color` | `blue green orange pink purple teal red gold` (a fixed palette that stays readable by day and night) |
| Type: `icon` | `box bacterium dna bullseye flask table-cells layer-group file-lines` |
| Type: `permissions` | `read`: `all` / `admin`. `create`: `all` / `admin`. `edit`: `owner` (creator or administrator, the default) / `admin` / `all`. A type only administrators read is invisible everywhere else: menus, search, links, formulas, downloads |
| Type: `permissions.personal` | `off` (the default), `all` (everyone may keep personal items of the type) or `admin` (only administrators). A type only administrators read has no personal collections |
| Type: `sequence_search` | The field the list's *sequence* search looks in: both strands, up to 5 mismatches, at least 6 bases |
| Field: `pictures_only` | `true` on a File field (also a checkbox on the Types page): only pictures (jpg, png, webp, gif, avif, heic, tif, bmp) are accepted, checked on the server; the file chooser filters to images |
| Type: `thumbnail` | (also set on the Types page) A File field of the type whose first image is the record's picture (record page and cards); its file chooser takes one image and shrinks it before upload |
| Type: `scan_fields` | The text fields holding the codes a product is known by (several per field, separated by commas, semicolons or new lines); switches on barcode scanning for the type; the first one receives the code on a new record |
| Type: `former_prefixes` | Old ID prefixes still open their records (written by `rename-prefix`) |
| Type: `bookable` | Switches booking on for the type's lab records (also on the Types page): `max_hours` (default 24, at most 336), `days_ahead` (default 30, at most 365) and `who` (`all`, the default, or `admin`). `{}` means all defaults. See [Booking](#booking) |
| Field types | `text longtext number date select multiselect bool url user ref file computed` |
| `required`, `help` | Must be filled in; a hint next to the label |
| `hidden` | Hidden everywhere, data kept (this is how a field is "removed" on the Types page) |
| `fold` | Sits in a folded section after the notes |
| `addable` | A choice field whose form takes new options |
| `source: "storage_places"` | A choice from the shared list of storage places, with *New place…* |
| `validate` | For sequence and reference data. `dna`: nucleotide letters only, shown in its own folded block, left out of word search. `doi`: DOIs only, shown as doi.org links |
| `display` (text) | `short`: a location, abbreviated (`Box 2 Well G3`, the full text underneath). `outdated`: as typed, marked `[outdated]`. `full`: as typed (the default) |
| `legacy` | A value carried over from a previous system: offered on the edit form only where a record has one, never on new records |
| `computed` + `expr` | Calculated when shown, never stored. A small safe formula language (no `eval`), e.g. `count(referenced_by('sample'))`, `join(', ', unique(flatten(values(refs('batch'), 'supplier'))))`, `age_days()`. A broken formula leaves the cell empty and is listed on the Types page |

A type definition without `color` or `icon` gets a colour derived from its name and a box icon. Types not placed on the Types page follow the saved ones alphabetically.
Unknown values are ignored, with a warning in the server log and on the Types page.

</details>

### Maintenance commands

<details>
<summary>Renaming prefixes, dropping fields, moving and erasing</summary>

Run them with the `sb` helper from the quick start (or without it when running from source). Each makes one git commit.

| Command | What it does |
|---|---|
| `shelfblazer drop-field <type> <field> [--yes]` | Removes a field from a type and from all its records |
| `shelfblazer rename-prefix <type> <XX> [--yes]` | New ID prefix (AB-12 becomes CD-12): files, links, mentions and bookings are rewritten or moved; the old IDs keep working |
| `shelfblazer lfs-setup [--rewrite-history --yes]` | Stores attached files in Git LFS in an existing repository |
| `shelfblazer move-to-personal <username> <IDs> [--from FILE] [--yes]` | Moves a person's own lab records into their personal collection (IDs or ranges such as `ST-34..ST-756`): new personal IDs, the lab IDs keep opening the records. A record that has bookings stays: only lab records can be booked |
| `shelfblazer erase-user <username> --yes [--leave-personal]` | Removes a person for good (see Security). Refuses while the person still has personal items (archived ones count): move them to the lab collection or archive them first |
| `shelfblazer maintenance on "message"` / `off` / `status` | Read-only maintenance mode, also on the Users page: only administrators (and these commands) change records; everyone else can search and read, sees the message on every page, and gets it instead of a form. It covers the AI assistant too. The switch is `instance/maintenance.json`, never in the data repository. Use it while you change many records at once, restore, or check the data |
| `shelfblazer set-password`, `set-passphrase`, `import-users` | Accounts from the command line (`import-users`: the stubs of an import folder) |

Without `--yes`, `drop-field`, `rename-prefix` and `move-to-personal` only show what they would change.
A running server picks up commits made by these commands, or by anything else, on its next page and before its next save. There is no need to restart it.

</details>

### Deployment and versions

[deploy/README.md](deploy/README.md) covers the container image, the compose files, running behind a reverse proxy, and how to release.
Versions follow [Semantic Versioning](https://semver.org); see [CHANGELOG.md](CHANGELOG.md).
To serve several groups from one server, run one instance per group: see Several groups on one server in [deploy/README.md](deploy/README.md).
Run one server process per instance: the file lock protects git, and the search index lives in memory (about 2,500 records).
Optional setting `SHELFBLAZER_TZ` (a time zone name such as `Europe/Zurich`): the lab's clock for [booking](#booking); without it the server's time is used.

## Security

- **People appear in git by user ID only** (`U` + 7 characters). Records store the ID, commits are authored `<ID> <ID@shelfblazer.invalid>`, and names stay in `users.json`.
  `erase-user` deletes the account and keeps its ID as a tombstone, so records then show "former member" without rewriting history. The command refuses while the person still has personal items; `--leave-personal` erases anyway, and those items stay for administrators only. Text people typed (names, e-mail addresses, phone numbers) and files they uploaded stay in the history and in every backup: scrubbing them takes `git filter-repo` and replacing the backups (design document, section 16).
- **What "hidden" means.** *Visible to others: off* (a personal collection), archived records and types only administrators read are hidden **in the app**. The data repository and its backups hold every record in clear text, with all of its history, so give the backup remote the same protection as the server. Personal collections are visible to everyone by default: tell people before they put anything private there.
- **Passwords:** 10 characters or more; the common ones (`password…`, `qwerty…`, runs of keys or digits, the lab's own name) and passwords containing the username are refused. The list of common passwords is short on purpose (no network, no data file): a long password of unrelated words is what protects.
- **Sign-up** needs the passphrase (12 characters or more) **and** an administrator's approval: a new account cannot sign in until an administrator switches it on (Users page, *Approve*). Clear the passphrase once everyone is on board.
- **Sign-in throttling:** 5 wrong passwords for one username from one address lock that pair for 5 minutes, and 100 from one address lock that address (an IPv6 /64 counts as one address). From any addresses together, 10 wrong passwords for one username in an hour slow that username down to one attempt every 15 seconds: guessing is held back, and nobody can lock a colleague out.
  Wrong sign-up passphrases: 5 per address per 5 minutes. Unknown usernames take as long to refuse as known ones. Failed sign-ins, wrong sign-up passphrases and wrong access tokens are written to the server log (`docker logs`) with the username and address.
- **Behind a reverse proxy**, the app runs with `--forwarded-allow-ips` naming the proxy (never `*`: the app warns at start), and the proxy should send the client address (nginx: `proxy_set_header X-Forwarded-For $remote_addr;`).
  The app then takes the right-most address that is not the proxy, so even an appended header cannot make a client choose its own address. See [deploy/README.md](deploy/README.md).
- **Set-password links** last 4 hours, work once, and do not work for a deactivated or waiting account. The server's access log shows `/reset/…` without the secret part; the proxy's log must not keep it either (deploy/README.md). Deactivating an account also ends its sessions and drops its links.
- **Sessions live on the server** (at most 20 browsers per person, 14 days). Signing out ends the session even for a copy of the cookie; changing a password or deactivating an account ends all of them.
  The look, colour mode and list preferences are separate cookies and stay.
- **Every check happens before any work:** permissions before a form or an upload is read, request size before the body is read.
  The limit is 4 MB for ordinary forms, and 5 files of 25 MB on record forms and uploads, which must state their size. Put the same limit in the proxy.
- **Access tokens (MCP, only when enabled):** stored as SHA-256 hashes, shown once, at most 5 per person, 90 days by default (a year at most), created only with the password, revoked with the account and when the password changes; wrong ones are throttled without ever locking a valid token or a sign-in. An agent has its owner's member rights, never more.
  **Text in records is untrusted:** what other members typed reaches a member's assistant as data. The server tells the assistant so (in its instructions, in the tools' descriptions and in `get_record`), which lowers the risk that a planted instruction is followed but cannot remove it. Keep per-call approval on for the write tools in your AI client; every change is committed "(via MCP)" and can be undone. Set `SHELFBLAZER_MCP=0` to switch the assistant off.
- **Pages:** a strict Content-Security-Policy, CSRF tokens on every form, escaped output, and downloads always sent as attachments.
  Programs, scripts, web pages, macro documents and disk images (`.exe .sh .js .py .html .svg .docm .xlsm .iso …`) are refused as uploads.
- **Read-only (maintenance) mode** stops changes to records and new sign-ups. It does not freeze accounts: people can still change their password, make tokens and set "Visible to others".

## Development

**ShelfBlazer is written entirely by [Claude Code](https://claude.com/claude-code).** People who run the inventory decide what it should do and
check the result; Claude Code writes the code, the tests and the documentation. The repository is set up so that an agent can keep doing so
safely, and so can you.

**How modular is it?** Fairly, and the tests hold it that way:
- **Core and web are separate.** `packages/shelfblazer` holds the records, git, permissions, checks and search, with no web code. `app/shelfblazer_app` is the web app and the assistant endpoint on top of it. `app/tests/test_boundaries.py` fails if the core imports anything of the web.
- **One module per feature.** Lists, records, import, bulk edit, scanning, moving to the lab collection, help, the admin pages: each registers its own pages and imports only the core and a few shared helpers, never another feature (the few exceptions are listed in that test, with their reason).
- **One place per rule.** Who may do what is decided in `perms.py`; the checks before saving have one entry point (`checks.review`) used by the form, the import and the assistant; the assistant's tools are thin wrappers around the same store. `test_visibility_matrix.py` tries every page and every assistant tool on records a person must not see.
- **Types and rules are data, not code.** A group's types, conventions and help text live in its data repository; `test_generic_text.py` checks that no page names one group's types.
- **The limit:** `store.py` (about 1,100 lines) is the hub most features touch, and a new field setting means changes in the core, the forms and the Types page together.

**Adding a feature with an agent.** Clone the repository, open it in Claude Code (or another coding agent) and start from a prompt such as:

```text
Read CLAUDE.md, README.md, and the parts of docs/design.md that concern <area>.
I would like ShelfBlazer to <what it should do, for whom, and why>.
Before writing code, tell me which modules and tests you would change, and what you would ask me to decide.
Then: write the tests first, keep the core free of web code, run `.venv/bin/python run_tests.py` until everything passes,
add a line under Unreleased in CHANGELOG.md, and update the README or the design document where behaviour changes.
```

[`CLAUDE.md`](CLAUDE.md) holds the house rules the agent follows.

**Contributing.** Fork the repository, work on a branch and open a pull request (a draft is fine, to talk early). Run `run_tests.py` first, and use your GitHub
no-reply address for your commits (GitHub: Settings, Emails), because the history is public. This repository is a copy made at each release,
so a pull request is not merged with GitHub's button: the maintainers take your commits into their working repository, release them and close the
pull request with a link to the release. You stay the author of your commits there, and the release commit credits you as co-author (only with a no-reply address).
The changelog names you if you agree.

<details>
<summary>Run from source, code layout, tests</summary>

### Run from source

Needs Python 3.10 or newer and `git` with `git-lfs`.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e packages -e app          # provides the `shelfblazer` command

.venv/bin/shelfblazer init-data --empty           # var/data with one starter type, and an `admin` account
.venv/bin/shelfblazer set-password admin
.venv/bin/shelfblazer run --port 8000             # add --https behind an HTTPS proxy
```

### Layout

| Path | What it is |
|---|---|
| `packages/shelfblazer/` | **Core package** (no web code). `store.py` (records, type definitions, counters, git commits under a file lock), `recordfile.py` (the file format), `fields.py` (what each field setting does, value checks), `perms.py` (permission rules), `schema_edit.py` (editing type definitions), `formula.py` (calculated fields), `auth.py` (accounts), `search.py`, `seqsearch.py`, `export.py`, `uploads.py`, `markdown.py`, `checks.py` (checks before saving), `helptext.py` (the group's Help section), `copylink.py` (what the copy buttons put on the clipboard) |
| `app/shelfblazer_app/` | **Web app**. `web.py` (builds the app and the helpers every page uses), `lists.py` (home, search, list pages), `records.py` (record pages, forms), `cells.py` (how values show on pages and in forms), `middleware.py` (body limit, security headers, error pages), `views.py` (icons, colours, times), `accounts.py` (sign-in, sign-up, your account), `help.py` (the Help page and its editor), `users_admin.py`, `types_admin.py`, `bulk.py`, `records_import.py`, `export.py`, `files.py`, `cli.py` (the `shelfblazer` command), `templates/`, `static/` |
| `packages/tests/`, `app/tests/` | Core unit tests; app tests (HTTP and command line) |
| `deploy/`, `Dockerfile` | Container image and compose files; see [deploy/README.md](deploy/README.md) |
| `var/` | The runtime home when running from source (git-ignored) |

### Tests

```bash
.venv/bin/python run_tests.py                 # both suites, one process per test file, as many at a time as there are cores
.venv/bin/python run_tests.py import look     # only the test files whose name contains "import" or "look"
.venv/bin/python run_tests.py --changed       # only what your uncommitted changes call for
.venv/bin/python run_tests.py --since main    # the same, also counting the commits since "main" (any git point)
```

`--changed` runs a web feature's own tests and a few checks of the whole project. A change to the core, to shared page code or to a path
it does not know runs everything except the backup tests, which run only when `deploy/` changes. The lists are at the top of
`run_tests.py`. It can miss a side effect, so run everything before a release (CI also does on every push to `main`).

`run_tests.py` runs the same tests with the same flags as the two plain commands below, about four times faster on an 8-core machine
(every test uses its own temporary folder and git repository, so files can run side by side; on a Mac whose `git` is the `/usr/bin/git` shim it also uses the real git, which
roughly halves the run). The plain commands still work:

```bash
.venv/bin/python -W error::ResourceWarning -m unittest discover -s packages/tests
.venv/bin/python -W error::ResourceWarning -m unittest discover -s app/tests
```

</details>

## License

ShelfBlazer is free software, released under the [GNU Affero General Public License, version 3 or later](LICENSE).
You may use, change and share it; if you run a changed version for other people over a network, offer them its source code (section 13 of the license).
Bundled third-party files keep their own licences, kept next to them in `app/shelfblazer_app/static/`: Font Awesome Free icons (CC BY 4.0), zxing-wasm (MIT) and zxing-cpp (Apache-2.0).
