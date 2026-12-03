"""How the Dash callbacks reach the configuration service (plan 4b, Task 6).

The configuration service (``api/config_service.py``) holds the one
configuration of the process. A Dash tab keeps a copy in its ``app-config``
Store, which follows the service through the tab's ``config-version`` Store
(``{"version", "edit_version", "running", "digest"}``: the service version
the copy was made from and its edit version, whether a run was active then,
and a digest of the copy without its watchlist block), and every change a
Dash
control makes is a service operation. This module holds what those callbacks
share: the service, the copy a tab holds, the source banner's Store value and
the toasts of a service result. It runs in the main process only: the service
is process state, and a background callback's worker holds none.
"""

import hashlib
import json
from typing import Any, Dict, Mapping, Optional, Tuple

from nanometa_live.viewmodels.configuration import DEFAULT_SOURCE_NAME

#: Shown beside the Configuration form when its unsaved edits were made on a
#: configuration that has since been changed elsewhere.
DRAFT_STALE_NOTE = ("This page's values are based on an older configuration. "
                    "Applying them is refused; review the current values and "
                    "apply again.")

#: The draft's key for the version its edits were made on.
DRAFT_VERSION_KEY = "_version"


def config_service():
    """The process's configuration service. Every server composition makes
    one (``install_config_service``); its absence is an error."""
    from nanometa_live.api.config_service import get_config_service

    service = get_config_service()
    if service is None:
        raise RuntimeError("No configuration service is registered in this process.")
    return service


def with_tab_watchlist(config: Mapping[str, Any],
                       tab_config: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The service's configuration as a tab's ``app-config`` holds it.

    The watchlist block is not the service's (plan 4d owns the watchlist): it
    is the live watchlist manager's, in the slim form every Store writer
    ships, or, when no watchlist is loaded, the block the tab already holds.
    """
    from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager

    out = dict(config)
    manager = get_watchlist_manager()
    if getattr(manager, "_loaded", False):
        out["watchlist"] = manager.export_config(slim=True)
    elif tab_config and "watchlist" in tab_config:
        out["watchlist"] = tab_config["watchlist"]
    return out


def copy_digest(config: Optional[Mapping[str, Any]]) -> str:
    """A digest of a tab's copy without its watchlist block, which plan 4d's
    watchlist writers keep in the copy. About 0.1 ms for a whole
    configuration, so the follow can check it on every tick."""
    body = {k: v for k, v in (config or {}).items() if k != "watchlist"}
    text = json.dumps(body, sort_keys=True, default=str)
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def held_for_tab(service, tab_config: Optional[Mapping[str, Any]],
                 status: Optional[Mapping[str, Any]] = None
                 ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(the tab's ``app-config``, its ``config-version``) for the service's
    configuration now, as the run state ``status`` makes it effective (the
    backend's when None). The version is read first: a change between the
    two reads is followed on the next comparison, never missed."""
    version, edit_version = service.versions()
    status = service.backend_status() if status is None else dict(status)
    config = with_tab_watchlist(service.effective_config(status), tab_config)
    return config, {"version": version, "edit_version": edit_version,
                    "running": bool(status.get("running")),
                    "digest": copy_digest(config)}


def held_is_current(held: Optional[Mapping[str, Any]], service,
                    tab_config: Optional[Mapping[str, Any]],
                    status: Optional[Mapping[str, Any]]) -> bool:
    """True when a tab's copy is what the service would give it now: the
    same version, the same run state, and the copy itself unchanged since
    it was written (a writer that wrote back an older copy moves the
    digest)."""
    if not isinstance(held, Mapping):
        return False
    return (held.get("version") == service.version
            and held.get("running") == bool((status or {}).get("running"))
            and held.get("digest") == copy_digest(tab_config))


def source_info(service) -> Dict[str, Any]:
    """The ``config-source`` Store value of the service's source: a loaded
    preset or the boot file by name (with the preset's file), the defaults
    otherwise."""
    _config, _version, name, _edit = service.held()
    if not name:
        return {"type": "default", "path": None, "name": DEFAULT_SOURCE_NAME}
    return {"type": "file", "path": service.preset_file(name), "name": name}


#: The title of a control's refusal of a page from another machine
#: (Correction C14); the sentence is the API's (``LOOPBACK_SENTENCE``).
REMOTE_REFUSAL_TITLE = "Change refused"


def remote_refusal() -> Optional[Tuple[str, str, str]]:
    """(title, sentence, level) when the request comes from a page on another
    machine, which no Dash control may change anything for (Correction
    C14); None for a page on this machine.

    Called in the main process only: a background callback's worker serves
    no request, so there it would answer None whatever the page. A changing
    job is therefore started from a request Store that a main-process gate
    writes after this check (owner's answer of 2026-12-03)."""
    from nanometa_live.app.utils.same_origin import (
        LOOPBACK_SENTENCE, request_from_another_machine)

    if request_from_another_machine():
        return REMOTE_REFUSAL_TITLE, LOOPBACK_SENTENCE, "warning"
    return None


def refusal_alert(refused: Tuple[str, str, str]):
    """A refusal (title, sentence, level) as an alert, for a control whose
    answer is shown beside it rather than as a toast (the owner's extension
    of C14, 2026-12-03: the Kraken2 download, the bundle import and the
    watchlist's feedback lines)."""
    import dash_bootstrap_components as dbc
    from dash import html

    title, sentence, level = refused
    return dbc.Alert([html.Strong(f"{title}: "), sentence], color=level,
                     className="mt-2 py-2")


def notification(title: str, message: str, level: str) -> Dict[str, Any]:
    """A ``notification-trigger`` toast."""
    return {"title": title, "message": message, "color": level}


def toast_message(title: str, message: str, level: str) -> Dict[str, Any]:
    """A ``toast-message`` toast."""
    return {"type": level, "title": title, "message": message}


def result_words(result) -> Optional[Tuple[str, str, str]]:
    """(title, message, level) of a service result: its notice, or its
    refusal's words; None when it says nothing (a switch to the offline mode
    already held)."""
    if result.ok:
        return result.notice
    refusal = result.refusal
    return refusal.title, refusal.message, refusal.level


def dated_draft(form: Mapping[str, Any], held: Optional[Mapping[str, Any]],
                draft: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The Configuration form's draft of unsaved edits ``form`` with the
    version they were made on: the edit version the tab held at the first
    edit, kept while the draft lives, so an Apply of it is refused as stale
    once the configuration changed elsewhere (and not after the offline
    switch alone, which does not move the edit version)."""
    based_on = (draft_version(draft) if isinstance(draft, Mapping) and draft
                else held_edit_version(held))
    return {**form, DRAFT_VERSION_KEY: based_on}


def draft_version(draft: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The version a draft's edits were made on, or None."""
    return (draft or {}).get(DRAFT_VERSION_KEY) if isinstance(draft, Mapping) else None


def form_version(held: Optional[Mapping[str, Any]],
                 draft: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The version a Configuration form's values were based on: its draft's
    when it holds unsaved edits, else the edit version the tab's copy
    holds."""
    if isinstance(draft, Mapping) and draft:
        return draft_version(draft)
    return held_edit_version(held)


def held_version(held: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The version a tab's ``config-version`` Store says its copy holds."""
    return held.get("version") if isinstance(held, Mapping) else None


def held_edit_version(held: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The edit version a tab's ``config-version`` Store says its copy holds
    (the version of the last change other than the offline switch; the
    version itself in a Store written before the edit version existed)."""
    if not isinstance(held, Mapping):
        return None
    return held.get("edit_version") or held.get("version")


def refused_marker(draft: Optional[Mapping[str, Any]],
                   held: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The ``config-draft-refused`` value after an Apply refused as stale:
    the version the refused form's values were based on."""
    return {"version": form_version(held, draft)}


def superseded_marker(draft: Optional[Mapping[str, Any]],
                      held: Optional[Mapping[str, Any]],
                      new_held: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    """The ``config-draft-refused`` value after this tab's Apply was taken:
    the version the applied form's values were based on, when the Apply
    moved the edit version (None otherwise). A form-change check that
    answers after the Apply writes the applied values back dated with that
    version; ``live_draft`` then discards them as it discards a refused
    draft, so they are not marked stale and the next Apply is not refused
    (final fix wave, S-m2)."""
    based_on = form_version(held, draft)
    if based_on is None or based_on == held_edit_version(new_held):
        return None
    return {"version": based_on}


def live_draft(draft: Optional[Mapping[str, Any]],
               refused: Optional[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    """The draft, or None when its edits are those of an Apply refused as
    stale, or of this tab's own Apply already taken (a form-change check
    that answered after it wrote them back). A refusal asked the operator
    to review the current values, and a taken Apply holds them, so those
    edits are not shown, marked or applied again."""
    if (draft and isinstance(refused, Mapping) and "version" in refused
            and draft_version(draft) == refused["version"]):
        return None
    return draft


def draft_is_stale(held: Optional[Mapping[str, Any]],
                   draft: Optional[Mapping[str, Any]]) -> bool:
    """True when the tab's copy holds a known version and a draft's edits
    were made on another edit version (or on none recorded): an Apply of
    the form would then be refused as stale."""
    now = held_edit_version(held)
    return bool(draft) and now is not None and draft_version(draft) != now
