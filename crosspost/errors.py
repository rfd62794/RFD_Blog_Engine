class CrosspostError(Exception):
    """A failure that should end the run with one clear line and a non-zero exit."""


class LedgerConflict(CrosspostError):  # noqa: N818
    """The ledger changed since it was read (generation precondition failed)."""
