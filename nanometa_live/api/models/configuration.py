"""Configuration responses (plan 4b): ``GET``/``PUT /config``, its write
routes, the saved configurations, the path check and the folder listing.

Every word, bound, option and state is decided in
``viewmodels/configuration.py`` and ``api/config_service.py``; these models
carry it. ``value_text`` is the value in the form a page sends back (a text,
a boolean for a switch, a list of texts for a multiple choice).
"""

from typing import Dict, List, Literal, Optional, Union

from pydantic import BaseModel

from nanometa_live.viewmodels import configuration as cv
from nanometa_live.viewmodels import configuration_groups as cg

FieldKind = Literal["path", "text", "choice", "multi", "integer",
                    "integer_or_empty", "decimal", "switch", "source"]
FeedbackLevel = Literal["ok", "info", "warning", "danger"]
NoticeLevel = Literal["success", "info", "warning", "danger"]
ConfigRefusalLevel = Literal["danger", "warning", "info"]
ProcessingMode = Literal["batch", "realtime"]


class ConfigOptionView(BaseModel):
    """One option of a choice or multiple-choice field."""
    value: str
    label: str


class ConfigShownWhenView(BaseModel):
    """The field is shown while the field ``key`` holds one of ``values``."""
    key: str
    values: List[str]


class ConfigModeStateView(BaseModel):
    """A field's state in one processing mode: whether it can be edited,
    its help, and the value it is held at (null: its own value)."""
    mode: ProcessingMode
    enabled: bool
    help: Optional[str]
    value: Optional[bool]


class ConfigFieldView(BaseModel):
    """One field as the page shows it (``FieldView``)."""
    key: str
    label: str
    help: Optional[str]
    tooltip: Optional[str]
    kind: FieldKind
    value_text: Union[bool, str, List[str]]
    options: List[ConfigOptionView]
    minimum: Optional[float]
    maximum: Optional[float]
    step: Optional[float]
    #: The minimum itself is refused (the E-value's 0).
    minimum_exclusive: bool
    enabled: bool
    note: Optional[str]
    note_level: Optional[FeedbackLevel]
    placeholder: Optional[str]
    badge: Optional[str]
    required: bool
    #: Shown for the configuration's own values.
    shown: bool
    #: The rule a draft follows; null: always shown.
    shown_when: Optional[ConfigShownWhenView]
    #: The field's state in each processing mode, where it depends on it.
    by_mode: List[ConfigModeStateView]
    #: The sentence a refused number reads (number fields only).
    refusal: Optional[str]
    #: The field offers a folder browser.
    browse: bool
    #: The fields whose applied values the note describes: not shown while
    #: the page's draft edits one of them.
    note_follows: List[str]

    @classmethod
    def from_view(cls, f: cv.FieldView) -> "ConfigFieldView":
        value = list(f.value_text) if isinstance(f.value_text, tuple) \
            else f.value_text
        shown_when = None
        if f.shown_when:
            shown_when = ConfigShownWhenView(key=f.shown_when[0],
                                             values=list(f.shown_when[1]))
        return cls(
            key=f.key, label=f.label, help=f.help, tooltip=f.tooltip,
            kind=f.kind, value_text=value,
            options=[ConfigOptionView(value=v, label=label)
                     for v, label in f.options],
            minimum=f.minimum, maximum=f.maximum, step=f.step,
            minimum_exclusive=f.minimum_exclusive, enabled=f.enabled,
            note=f.note, note_level=f.note_level, placeholder=f.placeholder,
            badge=f.badge, required=f.required, shown=f.shown,
            shown_when=shown_when,
            by_mode=[ConfigModeStateView(mode=m.mode, enabled=m.enabled,
                                         help=m.help, value=m.value)
                     for m in f.by_mode],
            refusal=f.refusal, browse=f.browse, note_follows=list(f.note_follows))


class ConfigGroupView(BaseModel):
    """One group of the form, in form order. ``advanced``: drawn collapsed
    until opened, as in Dash's Advanced accordion; ``note``: the sentence
    Dash draws with the group; ``tooltip``: its heading's tooltip."""
    title: str
    advanced: bool
    note: Optional[str]
    tooltip: Optional[str]
    fields: List[ConfigFieldView]


class ConfigurationViewModel(BaseModel):
    """The Configuration form of one configuration version."""
    version: str
    groups: List[ConfigGroupView]
    #: Where the next Start writes; during a run, the run's folder.
    derived_results_folder: str
    #: A run is active and keeps its folders.
    run_pinned: bool
    pinned_note: Optional[str]
    offline: bool
    source_name: str
    #: The version a page's draft is based on and sends with Apply: the
    #: version of the last change other than the offline switch, which a
    #: draft's Apply is not refused for.
    edit_version: str

    @classmethod
    def from_view(cls, v: cv.ConfigurationView) -> "ConfigurationViewModel":
        return cls(
            version=v.version,
            groups=[ConfigGroupView(title=title,
                                    advanced=title in cg.ADVANCED_GROUPS,
                                    note=cg.GROUP_NOTES.get(title),
                                    tooltip=cg.GROUP_TOOLTIPS.get(title),
                                    fields=[ConfigFieldView.from_view(f)
                                            for f in fields])
                    for title, fields in v.groups],
            derived_results_folder=v.derived_results_folder,
            run_pinned=v.run_pinned, pinned_note=v.pinned_note,
            offline=v.offline, source_name=v.source_name,
            edit_version=v.edit_version or v.version)


class ConfigNoticeView(BaseModel):
    """What an accepted change says (Dash's toast as data)."""
    title: str
    message: str
    level: NoticeLevel


class ConfigRefusalView(BaseModel):
    """A change that was refused and changed nothing. ``fields`` holds the
    sentence of each refused field, by key, in form order."""
    title: str
    message: str
    level: ConfigRefusalLevel
    fields: Dict[str, str]


class ConfigStaleView(BaseModel):
    """A change based on a version that is not current: the current view
    and the sentence that says so."""
    view: ConfigurationViewModel
    message: str


class ConfigurationResponse(BaseModel):
    """The answer of ``GET /config`` and of every configuration write.

    200: ``view`` (and ``notice`` after a change). 409: ``refusal`` or
    ``stale``. At most one of ``view``, ``refusal`` and ``stale`` is set.
    A refusal of a write changed nothing, except one whose message says the
    change was made and only the view could not be built.
    """
    #: The epoch of the hub snapshot the view read (the run status and the
    #: sample names); 0 when it could not be read.
    epoch: int
    view: Optional[ConfigurationViewModel] = None
    notice: Optional[ConfigNoticeView] = None
    refusal: Optional[ConfigRefusalView] = None
    stale: Optional[ConfigStaleView] = None


class ConfigPresetView(BaseModel):
    """One saved configuration: its name (the address of Load and Delete),
    the label the list shows, when it was saved and whether it can be
    deleted ("last-session", the automatic save, cannot)."""
    name: str
    label: str
    saved_at: str
    deletable: bool


class ConfigPresetsResponse(BaseModel):
    """``GET /config/presets``: the saved configurations, newest first;
    ``error`` says why none could be listed."""
    presets: List[ConfigPresetView]
    error: Optional[str]


class ConfigPathFeedbackView(BaseModel):
    level: FeedbackLevel
    sentence: str


class ConfigPathCheckResponse(BaseModel):
    """``GET /config/path-check``: the sentence a typed path earns in a
    field, or null (an empty text, a field without a check)."""
    field: str
    feedback: Optional[ConfigPathFeedbackView]


class ConfigFolderView(BaseModel):
    """One folder inside the listed one. ``path`` is the listed folder and
    the name, not resolved; ``link`` marks a symbolic link to a folder."""
    name: str
    path: str
    link: bool


class ConfigFileView(BaseModel):
    """An archive file inside the listed folder (archive mode). ``path`` is
    the listed folder and the name, not resolved; ``link`` marks a symbolic
    link to a file."""
    name: str
    path: str
    link: bool


class ConfigFoldersResponse(BaseModel):
    """``GET /config/folders``: the folders inside one folder.

    ``path`` is the folder listed (normalised, links not resolved),
    ``parent`` the folder above it (null at the root). ``more`` says how
    many folders (and archives) past the limit are not listed; ``error``
    says why the folder could not be listed (then ``folders`` is empty).
    ``files`` holds the ``.tar.gz``, ``.tgz``, ``.tar`` and ``.zip`` files
    in archive mode (``mode=archive``), and is empty otherwise.
    """
    path: str
    parent: Optional[str]
    folders: List[ConfigFolderView]
    more: Optional[str]
    error: Optional[str]
    files: List[ConfigFileView]


class ConfigNotFoundView(BaseModel):
    """The 404 of a saved configuration that is not listed."""
    detail: str
