"""Small presentation helpers for templates and pages: colour slots, icons, initials, relative times. No state."""
import datetime, re, zlib
from collections import Counter

from markupsafe import Markup, escape


def hue_of(key):
    """Stable colour slot 1..8 for an option value, a person or a type without a colour setting."""
    return 1 + zlib.crc32(str(key).encode("utf-8")) % 8


def person_hue(users, uid):
    """Colour slot 1..8 of a person: people take the eight colours in turn, in the order their accounts were made, so the first eight never
    share one and nobody's colour changes when someone joins. Someone with no account any more keeps the colour their ID gives."""
    place = users.places().get(uid)
    return hue_of(uid) if place is None else 1 + place % 8


def svg_icon(name, cls=""):
    """Flat SVG icon: a Font Awesome Free glyph from the local sprite (static/icons.svg)."""
    return Markup(f'<svg class="ico {escape(cls)}" aria-hidden="true" focusable="false"><use href="/static/icons.svg#{escape(name)}"></use></svg>')


def initials(name):
    words = re.findall(r"\w+", name or "", re.UNICODE)
    if not words:
        return "?"
    return (words[0][0] + words[-1][0]).upper() if len(words) > 1 else words[0][:2].upper()


def owner_tags(names):
    """{user ID: the short name that follows someone else's personal ID, PL-P3[AG]} for all accounts ({user ID: display name}):
    the initials; people who would share them get one more letter of the last name (AGr), and the full name if that does not tell them apart."""
    def longer(name):
        words = re.findall(r"\w+", name or "", re.UNICODE)
        if len(words) > 1:
            return words[0][0].upper() + words[-1][:2].capitalize()
        return words[0][:3].capitalize() if words else name

    tags = {uid: initials(n) for uid, n in names.items()}
    for form in (longer, lambda name: name):
        seen = Counter(t.casefold() for t in tags.values())
        tags = {uid: form(names[uid]) if seen[t.casefold()] > 1 else t for uid, t in tags.items()}
    return tags


def time_ago(iso):
    """'just now', '12 min ago', '1 h ago', 'yesterday', '3 days ago', then the date."""
    try:
        then = datetime.datetime.fromisoformat(iso)
    except ValueError:
        return iso[:10]
    secs = (datetime.datetime.now(then.tzinfo) - then).total_seconds()
    if secs < 60: return "just now"
    if secs < 3600: return f"{int(secs // 60)} min ago"
    if secs < 86400: return f"{int(secs // 3600)} h ago"
    days = (datetime.datetime.now(then.tzinfo).date() - then.date()).days
    return "yesterday" if days == 1 else f"{days} days ago" if days < 7 else then.strftime("%d %b %Y")


def day_label(iso):
    """(day key, label) for an event time: "Today", else the date as the app writes it (11 Nov 2026)."""
    try:
        then = datetime.datetime.fromisoformat(iso)
    except ValueError:
        return iso[:10], iso[:10]
    today = datetime.datetime.now(then.tzinfo).date()
    return then.date().isoformat(), "Today" if then.date() == today else then.strftime("%d %b %Y")
