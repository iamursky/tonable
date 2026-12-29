"""What Tonable knows about roles, genres and Native Instruments libraries: sounds.json.

Apart from sounds.py, because the server must start without numpy.
"""

import json
from importlib.resources import files

KNOWLEDGE = json.loads(files("tonable").joinpath("sounds.json").read_text("utf-8"))
ROLES = tuple(KNOWLEDGE["roles"])
GENRES = tuple(KNOWLEDGE["genres"])
# Heard in the numbers, not tagged by the maker.
MEASURED = ("warm", "low", "wide", "mono", "fast", "slow")
WORDS = (*KNOWLEDGE["words"], *MEASURED)


class SoundsError(Exception):
    """The catalogue is missing or the question makes no sense; for the model."""
