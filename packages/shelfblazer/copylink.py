"""What goes on the clipboard when a person copies a record's link (design 6, "Copying a record's link").

The server builds the texts, so that the rules live in one place and are tested; the browser only puts them on the clipboard. The
address starts with the placeholder ``{origin}``: the page's script replaces it with the address the person is using, so the server
does not need to know its public name. Which form is used is the person's choice, stored with the account."""
import html, re
from urllib.parse import quote

FORMATS = ("link_name", "link", "id_name", "id")
LABELS = {"link_name": "Link and name", "link": "Link only", "id_name": "ID and name", "id": "ID only"}
DEFAULT = "link_name"
ORIGIN = "{origin}"

_ALWAYS = re.compile(r"([\\*\[\]`<>])")
_UNDERSCORE = re.compile(r"(?<![^\W_])_|_(?![^\W_])")        # an underscore that does not sit between two letters or digits


def escape(text):
    """Text as it can stand in a Markdown note: nothing in it turns into a link, emphasis, code or a tag."""
    text = _ALWAYS.sub(r"\\\1", " ".join(str(text or "").split()))
    return _UNDERSCORE.sub(r"\\_", text)


def format_of(user):
    """The format an account chose (the default when none, or an unknown one, is stored)."""
    chosen = (user or {}).get("copy_format")
    return chosen if chosen in FORMATS else DEFAULT


def texts(fmt, label, rid, name):
    """(plain text, HTML or None) to copy. ``label`` is the ID as the person sees it (ST-P3, ST-P3[AG]); ``rid`` is the ID in the
    address, which for someone else's personal item carries the owner. Link forms also give HTML, so that Confluence or Word get a real
    link; the plain text is Markdown."""
    fmt = fmt if fmt in FORMATS else DEFAULT
    name = " ".join(str(name or "").split())
    url = f"{ORIGIN}/r/{quote(rid, safe='~-')}"
    if fmt in ("id", "id_name"):
        return (f"{label} {escape(name)}" if fmt == "id_name" and name else label), None
    plain = f"[{escape(label)}]({url})"
    page = f'<a href="{html.escape(url)}">{html.escape(label)}</a>'
    if fmt == "link_name" and name:
        plain += " " + escape(name)
        page += " " + html.escape(name)
    return plain, page
