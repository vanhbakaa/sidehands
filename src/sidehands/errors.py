class SideError(Exception):
    """An error an agent can act on: a short code plus one sentence saying what to do next."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
