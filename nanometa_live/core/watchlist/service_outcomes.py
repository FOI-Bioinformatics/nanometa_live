"""The outcomes of the watchlist service's operations (plan 4d).

The outcome codes and the sentences the operations answer with, what boot
found (``StartupNote``), one operation's result (``WatchlistOutcome``), the
decorator that makes an operation answer with an outcome rather than raise
(``_never_raises``) and the exception a change raises to stop itself
(``_Refused``). ``nanometa_live.core.watchlist.service`` imports every name
from here; import them from there.

This module imports no pydantic and no ``nanometa_live.api`` module: the
Dash app imports it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from nanometa_live.core.watchlist.state_file import EntryRef

logger = logging.getLogger(__name__)

# Outcome codes.
OK = "ok"
UNKNOWN_ENTRY = "unknown_entry"
UNKNOWN_LIST = "unknown_list"
NOT_CUSTOM = "not_custom"
BUILTIN_LIST = "builtin_list"
CHANGED_SINCE_OPENED = "changed_since_opened"
INVALID = "invalid"
NOT_SAVED = "not_saved"
#: A change that was made (``ok``) and names switched-on lists that no
#: watchlist folder of the project holds (``adopt_state_file``).
LISTS_MISSING = "lists_missing"
#: A custom list that was switched off (the change was written and the
#: version moved) and whose file could not be deleted (``delete_list``).
FILE_NOT_REMOVED = "file_not_removed"
#: An operation that was asked for nothing the watchlist holds and changed
#: nothing (``apply_verification`` with no result naming an entry).
NOTHING_APPLIED = "nothing_applied"
#: Not done yet: the organism has a present alert, and the sentence asks
#: whether to switch it off (``viewmodels/organism_watch.switch_entry_off``).
CONFIRM_ALERT = "confirm_alert"

UNKNOWN_ENTRY_SENTENCE = "No watchlist entry has this id; the watchlist may have changed."
NOT_CUSTOM_SENTENCE = (
    "Only a custom species can be removed; an entry of a watchlist file can "
    "be switched off.")
BUILTIN_LIST_SENTENCE = "Only custom watchlists can be deleted."
CHANGED_SENTENCE = (
    "This entry was changed since the dialog was opened; nothing was saved. "
    "The current values are shown.")
FILE_NOT_REMOVED_SENTENCE = (
    "{name} is switched off and no longer screened, but its file could not "
    "be removed ({kind}); it is still listed and can be deleted again.")
#: The title under which a list switched off whose file stays is stated.
FILE_NOT_REMOVED_TITLE = "Watchlist file not removed"
NAME_REQUIRED_SENTENCE = "A species name is required."
#: The title under which Dash states a refused watchlist change.
NOT_CHANGED_TITLE = "Watchlist not changed"
#: The title of the question under ``CONFIRM_ALERT``.
CONFIRM_ALERT_TITLE = "Switch off an organism with a present alert?"
#: Its title when the results could not be read for an alert.
CONFIRM_UNCHECKED_TITLE = "Switch off a watched organism?"
NO_SERVICE_SENTENCE = (
    "The watchlist service is not running in this process; nothing was "
    "changed.")



@dataclass(frozen=True)
class StartupNote:
    """What boot found and used.

    ``source`` is ``file`` (the state file), ``previous`` (the previous copy,
    after the state file was found unreadable and moved aside), ``seeded``
    (the configuration's block, written as a new state file), ``empty``
    (seeded, and nothing is watched) or ``unreadable`` (the state file could
    not be opened; the configuration's block is used in memory and nothing
    is saved). ``unresolved`` are the state's records that name no organism
    of any available list; ``missing_lists`` the enabled list ids no
    watchlist folder holds. ``sentence`` states all of it, or is None when
    there is nothing to say.
    """

    source: str
    recovered_from: Optional[Path]
    unresolved: List[EntryRef] = field(default_factory=list)
    sentence: Optional[str] = None
    missing_lists: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class WatchlistOutcome:
    """The result of one operation: ``ok``, a ``code`` from the list above,
    a sentence for the operator and the service's version after it.
    ``changed`` is False for an accepted operation that asked for what the
    watchlist held already. ``entry_id`` is the entry that a question
    (``CONFIRM_ALERT``) is about, and ``title`` the question's."""

    ok: bool
    code: str
    sentence: str
    version: str
    changed: bool = True
    entry_id: Optional[str] = None
    title: Optional[str] = None


def _never_raises(operation):
    """An operation answers with an outcome, never an exception: anything
    unexpected is logged and answered as ``not_saved`` naming its type."""
    import functools

    @functools.wraps(operation)
    def wrapper(self, *args, **kwargs):
        try:
            return operation(self, *args, **kwargs)
        except Exception as exc:
            logger.exception("Watchlist operation %s failed", operation.__name__)
            return self._outcome(False, NOT_SAVED,
                                 f"The change was not saved ({type(exc).__name__}); "
                                 "the watchlist is unchanged.")

    return wrapper


class _Refused(Exception):
    """Raised inside a change to stop it; nothing is written."""

    def __init__(self, code: str, sentence: str):
        super().__init__(sentence)
        self.code = code
        self.sentence = sentence
