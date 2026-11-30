"""The errors the store raises (the web layer turns them into 403, 404, 409 and form messages)."""


class StoreError(Exception):
    pass

class NotFound(StoreError):
    pass

class Forbidden(StoreError):
    pass

class ReadOnly(Forbidden):
    """The read-only maintenance mode is on (readonly.py): only administrators change records. ``message``: what the administrator
    wrote when switching it on (may be empty)."""
    def __init__(self, message=""):
        self.message = message
        super().__init__("ShelfBlazer is read-only for maintenance" + (f" ({message})" if message else "")
                         + ": you can search and read, but nothing can be saved until it ends")

class Conflict(StoreError):
    pass

class ValidationError(StoreError):
    def __init__(self, errors):
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = errors
