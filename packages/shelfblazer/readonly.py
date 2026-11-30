"""Read-only maintenance mode: while it is on, only administrators (and maintenance commands) change records; everyone else can search
and read. The switch is a small file in the instance folder (never in the data repository, so it is neither committed nor restored with
the data): ``maintenance.json`` with the message people see, when it was switched on and by whom.

The store asks ``read(instance_dir)`` before every change (``Store.read_only``); the web pages show the message as a banner.
"""
import json, os, time

FILE = "maintenance.json"
MAX_MESSAGE = 200


def path(instance_dir):
    return os.path.join(instance_dir, FILE)


def read(instance_dir):
    """{"message", "since", "by"} while the mode is on, else None. A file that cannot be read counts as on, with a generic message:
    a broken switch must not silently reopen the data during maintenance."""
    p = path(instance_dir)
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"message": "", "since": None, "by": None}
    if not isinstance(data, dict):
        return {"message": "", "since": None, "by": None}
    return {"message": str(data.get("message") or "")[:MAX_MESSAGE], "since": data.get("since"), "by": data.get("by")}


def switch_on(instance_dir, message="", by=None):
    """Turn the mode on (or change its message). ``by``: the user ID of who did it, or None for the command line."""
    data = {"message": " ".join(str(message or "").split())[:MAX_MESSAGE], "since": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "by": by}
    tmp = path(instance_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path(instance_dir))
    return data


def switch_off(instance_dir):
    """Turn the mode off. Returns True when it was on."""
    try:
        os.remove(path(instance_dir))
        return True
    except FileNotFoundError:
        return False
