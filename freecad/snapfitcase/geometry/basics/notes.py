# SPDX-License-Identifier: MIT
"""Warnings that are common and often harmless, so that the user can turn them off by kind."""

TILT, SEAL, STIFF, THIN, RAISED, UNCOMMON, PARALLEL, LARGER, DROPS = "Tilt", "Seal", "Stiff", "ThinWall", "Raised", "Screws", "Parallel", "Larger", "Drops"
KINDS = {
    TILT: ("The board may tilt", "A board with fewer than three mounting holes"),
    SEAL: ("The gasket's sealing lip is short or missing", "With a thin gasket or a thin side wall"),
    STIFF: ("Snaps, latches or springs are stiff", "They bend more than is good for them, and may wear or break"),
    THIN: ("The side wall is thin", "Less than two lines of the nozzle, all over or behind the groove for the snaps"),
    RAISED: ("The batteries are raised", "To make room for screws, nuts or inserts below them"),
    UNCOMMON: ("There are no common screws of the right length", "For the board; with a suggestion for a distance that has some"),
    PARALLEL: ("Batteries in parallel must be alike", "Of the same type and equally charged"),
    LARGER: ("The case is larger than the contents need", "And the reason for that"),
    DROPS: ("The board and batteries are loose in the lid", "If only ribs hold them, in a case that stands on its lid"),
}


class Note(str):
    """The text of a warning of one of these KINDS.  Others are plain strings, and always shown."""

    def __new__(cls, kind, text):
        note = super().__new__(cls, text)
        note.kind = kind
        return note
