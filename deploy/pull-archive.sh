#!/usr/bin/env bash
# Fetch the encrypted archive FROM the server, from another machine (your laptop, an HPC transfer node). The server stores nothing and
# holds no credentials for the machine that keeps the backups: this script logs in to the server over ssh, the server runs
# backup-archive.sh with DEST "-", and the encrypted stream is saved here. Run it once a day (cron) where the backups should live.
#
#   deploy/pull-archive.sh SSH_TARGET DEST_DIR
#
# SSH_TARGET   user@host of the server.
# DEST_DIR     receives shelfblazer-YYYY-MM-DD.tar.gz.gpg (one per day; a second run on the same day replaces it), and last-archive.
#
# Settings (environment):
#   PULL_COMMAND  the command to run on the server. Leave it unset when the server's authorized_keys line for this key forces the
#                 command (recommended, see below). Otherwise e.g.
#                 "GPG_RECIPIENT=<fingerprint> /path/backup-archive.sh /path/to/runtime-home -"
#   PULL_SSH      the ssh command (default: ssh -o BatchMode=yes), e.g. "ssh -i ~/.ssh/pull_key -o IdentitiesOnly=yes -o BatchMode=yes".
#                 The server's host key must be in known_hosts already.
#   KEEP_DAILY, KEEP_MONTHLY   as in backup-archive.sh (default 30 days, then the 1st of the month for 12 months).
#
# Recommended server side: a dedicated key whose authorized_keys line forces the command and nothing else, so that a stolen key can
# only produce an encrypted archive:
#   command="GPG_RECIPIENT=<fingerprint> /path/backup-archive.sh /path/to/runtime-home -",restrict ssh-ed25519 AAAA... pull
# A failed or empty transfer is never kept: the file is written aside and renamed only when ssh succeeded.
set -euo pipefail

die() { echo "pull-archive: $*" >&2; exit 1; }

TARGET="${1:?usage: pull-archive.sh SSH_TARGET DEST_DIR}"
DEST="${2:?usage: pull-archive.sh SSH_TARGET DEST_DIR}"
KEEP_DAILY="${KEEP_DAILY:-30}"; KEEP_MONTHLY="${KEEP_MONTHLY:-12}"
PULL_SSH="${PULL_SSH:-ssh -o BatchMode=yes}"
mkdir -p "$DEST"; DEST="$(cd "$DEST" && pwd)"

TODAY="$(date -u +%F)"
NAME="shelfblazer-$TODAY.tar.gz.gpg"
TMP="$DEST/.$NAME.partial"
trap 'rm -f "$TMP"' EXIT

# word splitting of PULL_SSH is intended (it holds a command with options)
# shellcheck disable=SC2086
if [ -n "${PULL_COMMAND:-}" ]; then $PULL_SSH "$TARGET" "$PULL_COMMAND" > "$TMP"; else $PULL_SSH "$TARGET" > "$TMP"; fi \
  || die "the transfer from $TARGET failed"
# a real archive is never tiny; this catches a refused login or a server that printed nothing
[ "$(wc -c < "$TMP")" -gt 200 ] || die "the archive from $TARGET is empty or too small ($(wc -c < "$TMP") bytes)"
chmod 600 "$TMP"
mv "$TMP" "$DEST/$NAME"
echo "$(date -u +%FT%TZ) $NAME $(( ($(wc -c < "$DEST/$NAME") + 1023) / 1024 )) KB" > "$DEST/last-archive"

# retention: every archive for KEEP_DAILY days, then only those made on the 1st of a month, for KEEP_MONTHLY months
days_ago() { date -u -d "$1 days ago" +%F 2>/dev/null || date -u -v-"$1"d +%F; }
CUT_DAILY="$(days_ago "$KEEP_DAILY")"; CUT_MONTHLY="$(days_ago $((KEEP_MONTHLY * 31)))"
(cd "$DEST" && ls -1) | while read -r f; do
  [[ "$f" =~ ^shelfblazer-[0-9]{4}-[0-9]{2}-[0-9]{2}\.tar\.gz\.gpg$ ]] || continue
  d="${f#shelfblazer-}"; d="${d%.tar.gz.gpg}"
  if [[ "$d" < "$CUT_MONTHLY" ]] || { [[ "$d" < "$CUT_DAILY" ]] && [ "${d##*-}" != "01" ]; }; then rm -f "$DEST/$f"; fi
done
echo "pull-archive: wrote $DEST/$NAME"
