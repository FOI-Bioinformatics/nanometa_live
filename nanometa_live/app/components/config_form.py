"""
Configuration form component for Nanometa Live v2.0.

The form is organised into three visible tiers so the controls an operator
needs are not buried:

- **Essential Settings** (always visible): input/output folders, species
  database, processing mode, sample handling, how tools are run.
- **Confirmation Testing** (always visible): the validation on/off switch and
  its companion thresholds. Validation is a primary clinical control, so it is
  surfaced rather than hidden in Advanced.
- **Advanced Settings** (a multi-item accordion, collapsed by default): one
  navigable section per concern -- Pipeline Source, Database, Processing, Read
  Filtering, Analysis Options, Display, Performance.

Every field's label, help text, tooltip, badge, placeholder, bounds, choices
and starting value come from the field registry
(``viewmodels/configuration_fields.FIELDS``), the one definition the
configuration view and the React page read too. This module decides only the
layout: rows, columns, icons and colours.

Species watchlist management is handled in the Watchlist & Preparation tab.
"""

from dash import html, dcc
import dash_bootstrap_components as dbc

from nanometa_live.viewmodels.configuration_fields import FIELD_BY_WIDGET
from nanometa_live.viewmodels.configuration_groups import (
    CONFIRMATION_NOTE, CONFIRMATION_TOOLTIP, PIPELINE_SOURCE_NOTE,
    READ_FILTERING_LEAD, READ_FILTERING_NOTE,
)

_BADGE_STYLE = {"fontSize": "0.65rem", "verticalAlign": "middle"}


def _spec(widget):
    return FIELD_BY_WIDGET[widget]


def _info(info_id):
    return html.I(className="bi bi-info-circle text-muted ms-1", id=info_id)


def _label(widget, info_id=None, badge_color="secondary", status=None):
    """The field's label: its words, its badge, the required mark and the
    tooltip's info icon (or a status span)."""
    spec = _spec(widget)
    trailing = info_id or spec.badge or spec.required or status
    kids = [spec.label + " " if trailing else spec.label]
    if spec.badge:
        kids.append(dbc.Badge(spec.badge, color=badge_color, className="me-1",
                              style=_BADGE_STYLE))
    if spec.required:
        kids.append(html.Span("*", className="text-danger"))
    if info_id:
        kids.append(_info(info_id))
    if status:
        kids.append(status)
    return dbc.Label(kids, html_for=widget)


def _help(widget, icon=None, **kwargs):
    text = _spec(widget).help
    return dbc.FormText([html.I(className=icon), text] if icon else text, **kwargs)


def _tooltip(widget, target):
    return dbc.Tooltip(_spec(widget).tooltip, target=target)


def _number(widget):
    """A number input with the field's bounds, step and starting value."""
    spec = _spec(widget)
    kwargs = {"min": spec.minimum, "max": spec.maximum,
              "placeholder": spec.placeholder}
    return dbc.Input(id=widget, type="number",
                     step=spec.step if spec.step is not None else "any",
                     value=spec.default,
                     **{k: v for k, v in kwargs.items() if v is not None})


def _options(widget):
    return [{"label": label, "value": value} for value, label in _spec(widget).choices]


def _select(widget, **kwargs):
    return dbc.Select(id=widget, options=_options(widget),
                      value=_spec(widget).default, **kwargs)


def _switch(widget, **kwargs):
    spec = _spec(widget)
    return dbc.Switch(id=widget, label=spec.label, value=spec.default, **kwargs)


def _path_input(widget):
    """A path field with its Browse button and status slot. Validators walk
    the filesystem, so they fire on blur/Enter, not per keystroke (round-2
    audit, 2026-08-22)."""
    browse = {"nanopore-dir-input": "browse-nanopore-dir",
              "kraken-db-input": "browse-kraken-db",
              "results-dir-input": "browse-results-dir"}[widget]
    status = widget.replace("-input", "-status")
    return dbc.InputGroup([
        dbc.Input(id=widget, debounce=True, type="text",
                  placeholder=_spec(widget).placeholder),
        dbc.Button([html.I(className="bi bi-folder2-open me-1"), "Browse"],
                   id=browse, color="secondary", outline=True),
        dbc.InputGroupText(html.Span(id=status, children="")),
    ])


#: The form's fieldset: no frame of its own. While an Apply is answered it
#: also takes no pointer input (``FORM_FIELDS_PENDING_STYLE``): a disabled
#: fieldset disables native controls, and the style covers the searchable
#: dropdowns, which are not native.
FORM_FIELDS_STYLE = {"border": 0, "padding": 0, "margin": 0, "minWidth": 0}
FORM_FIELDS_PENDING_STYLE = {**FORM_FIELDS_STYLE, "pointerEvents": "none",
                             "opacity": 0.65}


def create_config_form():
    """
    Create the configuration form.

    Returns:
        A dash component representing the configuration form
    """
    # One fieldset holds every field: Apply disables it while its answer is
    # pending (apply_config_changes, running=), so no edit is typed that the
    # answer, or a follow of the service it brings, would then overwrite.
    return html.Fieldset(id="config-form-fields", disabled=False,
                         style=FORM_FIELDS_STYLE, children=[
        _essential_settings_card(),
        _confirmation_testing_card(),
        dbc.Accordion(
            [
                _pipeline_source_item(),
                _database_settings_item(),
                _processing_settings_item(),
                _read_filtering_item(),
                _analysis_options_item(),
                _display_settings_item(),
                _performance_item(),
            ],
            start_collapsed=True,
            always_open=False,
            className="mb-4",
        ),
    ])


def _essential_settings_card():
    """Essential settings: always visible. Start-here card."""
    return dbc.Card([
        dbc.CardHeader([
            html.Div([
                html.I(className="bi bi-gear-fill me-2", style={"fontSize": "20px"}),
                html.H5("Essential Settings", className="mb-0 d-inline"),
                dbc.Badge("Start here", color="primary", className="ms-2",
                          style={"fontSize": "0.7rem", "verticalAlign": "middle"})
            ], className="d-flex align-items-center")
        ]),
        dbc.CardBody([
            # The input folder. Labelled as INPUT (2026-05-07) because
            # "Nanopore Output Directory" was confused with the results
            # folder; the config key ``nanopore_output_directory`` is unchanged.
            dbc.Row([
                dbc.Col([
                    _label("nanopore-dir-input", "nanopore-dir-info", badge_color="info"),
                    _path_input("nanopore-dir-input"),
                    _help("nanopore-dir-input", icon="bi bi-arrow-down-circle me-1"),
                    _tooltip("nanopore-dir-input", "nanopore-dir-info"),
                    html.Div(id="nanopore-dir-feedback", className="mt-1")
                ], md=12)
            ], className="mb-4"),
            _input_mode_rows(),
            # Negative controls. A multi-select rather than free text because
            # is_negative_control matches the sample name exactly: a typo or a
            # stray space looks declared and silently does nothing. Options are
            # the detected samples plus whatever is already saved, so a control
            # can be declared before any data exists and a name that is not
            # currently present is never dropped.
            dbc.Row([
                dbc.Col([
                    _label("negative-controls-input", "negative-controls-info"),
                    dcc.Dropdown(
                        id="negative-controls-input",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder=_spec("negative-controls-input").placeholder,
                    ),
                    _tooltip("negative-controls-input", "negative-controls-info"),
                    _help("negative-controls-input"),
                ], md=12)
            ], className="mb-4"),
            dbc.Row([
                dbc.Col([
                    _label("kraken-db-input", "kraken-db-info"),
                    _path_input("kraken-db-input"),
                    _tooltip("kraken-db-input", "kraken-db-info"),
                    html.Div(id="kraken-db-feedback", className="mt-1")
                ], md=12)
            ], className="mb-4"),
            # Run name: it names this run's results folder,
            # <project>/results/<run name>. The key remains ``analysis_name``.
            dbc.Row([
                dbc.Col([
                    _label("analysis-name-input", "analysis-name-info"),
                    dbc.Input(
                        id="analysis-name-input",
                        type="text",
                        placeholder=_spec("analysis-name-input").placeholder,
                    ),
                    _help("analysis-name-input", icon="bi bi-folder me-1"),
                    _tooltip("analysis-name-input", "analysis-name-info"),
                ], md=12)
            ], className="mb-4"),
            # Results folder: an optional override. Empty means the folder is
            # derived from the Run name; the key is ``results_dir_override``.
            dbc.Row([
                dbc.Col([
                    _label("results-dir-input", "results-dir-info"),
                    _path_input("results-dir-input"),
                    _tooltip("results-dir-input", "results-dir-info"),
                    _help("results-dir-input", icon="bi bi-arrow-up-circle me-1"),
                    # Advisory when the chosen folder already holds results
                    # (populated by validate_results_directory).
                    html.Div(id="results-dir-feedback", className="mt-1"),
                ], md=12)
            ], className="mb-4"),
            # How tools are run. Conda is the project convention (CLAUDE.md);
            # Docker is kept for workstations that have Docker Desktop.
            dbc.Row([
                dbc.Col([
                    _label("pipeline-profile-input", "profile-info"),
                    # No browser persistence of its own: the session draft
                    # restores an unsaved choice and the dirty check marks it
                    # Modified (with persistence a reload showed the unapplied
                    # engine as unmodified; Task 9 finding C).
                    _select("pipeline-profile-input"),
                    _tooltip("pipeline-profile-input", "profile-info"),
                    _help("pipeline-profile-input"),
                ], md=12)
            ], className="mb-4"),
        ])
    ], className="mb-4", style={"boxShadow": "0 4px 6px rgba(0,0,0,0.1)"})


def _input_mode_rows():
    """The Input Mode Settings heading and its row: processing mode, sample
    handling (with the auto-detect line) and the sample name."""
    return html.Div([
        dbc.Row([
            dbc.Col([
                html.Div([
                    html.I(className="bi bi-sliders me-2", style={"fontSize": "16px"}),
                    html.Strong("Input Mode Settings", className="mb-0 d-inline")
                ], className="d-flex align-items-center mb-2 text-muted"),
            ], md=12)
        ]),
        dbc.Row([
            dbc.Col([
                _label("processing-mode-input", "processing-mode-info"),
                _select("processing-mode-input"),
                _tooltip("processing-mode-input", "processing-mode-info"),
                _help("processing-mode-input"),
            ], md=4),
            dbc.Col([
                _label("sample-handling-input", "sample-handling-info"),
                _select("sample-handling-input"),
                _tooltip("sample-handling-input", "sample-handling-info"),
                # Auto-detect preview line, populated by a callback in
                # config_tab.py from the input folder and the selection.
                html.Div(id="sample-handling-autodetect", className="mt-1",
                         children=""),
                _help("sample-handling-input"),
            ], md=4),
            dbc.Col([
                _label("sample-name-input", "sample-name-info"),
                dbc.Input(id="sample-name-input", type="text",
                          value=_spec("sample-name-input").default,
                          placeholder=_spec("sample-name-input").placeholder),
                _tooltip("sample-name-input", "sample-name-info"),
                _help("sample-name-input"),
            ], md=4, id="sample-name-col")
        ], className="mb-4"),
    ])


def _confirmation_testing_card():
    """
    Confirmation Testing (validation): always visible.

    Promoted out of Advanced Settings -- the validation on/off switch is a
    primary clinical control, so the operator should not have to expand an
    accordion to find it. All validation controls live here together,
    including the percent-identity threshold that previously sat in the Read
    Filtering card.
    """
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-shield-check me-2"),
            html.H5("Confirmation Testing", className="mb-0 d-inline"),
            dbc.Badge("Validation", color="info", className="ms-2",
                      style={"fontSize": "0.7rem", "verticalAlign": "middle"}),
            html.I(className="bi bi-info-circle text-muted ms-2",
                   id="validation-section-info",
                   style={"fontSize": "0.85rem", "cursor": "help"}),
            dbc.Tooltip(CONFIRMATION_TOOLTIP, target="validation-section-info"),
        ]),
        dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    # On by default: on-demand validation resumes against the
                    # pipeline's work cache, so only new pairs run.
                    _switch("blast-validation-input"),
                    _help("blast-validation-input"),
                ], md=4),
                dbc.Col([
                    _label("validation-method-input", "validation-method-info"),
                    # minimap2 is the default: fast, ONT-optimised, with
                    # coverage plots; BLAST is 5-10x slower per pair.
                    dcc.Dropdown(
                        id="validation-method-input",
                        options=_options("validation-method-input"),
                        value=_spec("validation-method-input").default,
                        clearable=False
                    ),
                    _tooltip("validation-method-input", "validation-method-info"),
                ], md=4),
                dbc.Col([
                    _label("e-value-cutoff-input", "evalue-info"),
                    _number("e-value-cutoff-input"),
                    _help("e-value-cutoff-input"),
                    _tooltip("e-value-cutoff-input", "evalue-info"),
                ], md=4)
            ]),
            dbc.Row([
                dbc.Col([
                    _label("minimap2-preset-input", "minimap2-preset-info"),
                    # Options stay within nanometanf's schema enum (map-ont /
                    # map-pb / map-hifi): an "sr" option was rejected at launch
                    # and silently coerced back to map-ont. Nanopore amplicons
                    # keep the ONT error profile, so map-ont is right for them.
                    _select("minimap2-preset-input"),
                    _help("minimap2-preset-input"),
                    _tooltip("minimap2-preset-input", "minimap2-preset-info"),
                ], md=6),
                dbc.Col([
                    _label("minimap2-min-mapq-input", "mapq-info"),
                    _number("minimap2-min-mapq-input"),
                    _help("minimap2-min-mapq-input"),
                    _tooltip("minimap2-min-mapq-input", "mapq-info"),
                ], md=6)
            ], className="mt-3"),
            # The percent-identity threshold (moved here from Read Filtering
            # on 2026-05-31) and the minimum-read gate of on-demand Validate.
            dbc.Row([
                dbc.Col([
                    _label("validation-identity-input", "validation-identity-info"),
                    _number("validation-identity-input"),
                    _help("validation-identity-input"),
                    _tooltip("validation-identity-input", "validation-identity-info"),
                ], md=6),
                dbc.Col([
                    _label("min-reads-for-validation-input",
                           "min-reads-for-validation-info"),
                    _number("min-reads-for-validation-input"),
                    _help("min-reads-for-validation-input"),
                    _tooltip("min-reads-for-validation-input",
                             "min-reads-for-validation-info"),
                ], md=6),
            ], className="mt-3"),
            dbc.Row([
                dbc.Col([
                    _label("genome-cache-dir-input", "genome-cache-info"),
                    dbc.Input(
                        id="genome-cache-dir-input",
                        # Validators walk the filesystem; fire on blur/Enter,
                        # not per keystroke (round-2 audit, 2026-08-22).
                        debounce=True,
                        type="text",
                        value="",
                        placeholder=_spec("genome-cache-dir-input").placeholder,
                    ),
                    _help("genome-cache-dir-input"),
                    _tooltip("genome-cache-dir-input", "genome-cache-info"),
                ], md=12)
            ], className="mt-3"),
            html.Div([
                html.I(className="bi bi-info-circle me-2"),
                html.Span(CONFIRMATION_NOTE, className="text-muted small")
            ], className="mt-2")
        ])
    ], className="mb-4", style={"boxShadow": "0 4px 6px rgba(0,0,0,0.1)"})


def _pipeline_source_item():
    """Advanced: where the nanometanf pipeline is loaded from, plus offline mode."""
    return dbc.AccordionItem([
        dbc.Row([
            dbc.Col([
                _label("pipeline-source-type-input", "pipeline-source-info"),
                _select("pipeline-source-type-input"),
                _help("pipeline-source-type-input"),
                _tooltip("pipeline-source-type-input", "pipeline-source-info"),
            ], md=4),
            dbc.Col([
                _label("pipeline-branch-input", "pipeline-branch-info"),
                _select("pipeline-branch-input"),
                _help("pipeline-branch-input"),
                _tooltip("pipeline-branch-input", "pipeline-branch-info"),
            ], md=4, id="pipeline-branch-col"),
            dbc.Col([
                # The label's words and the help follow the source kind
                # (toggle_pipeline_source_fields): a repository URL from a
                # configuration file is named as one (CFG-65).
                dbc.Label([
                    html.Span(_spec("pipeline-local-path-input").label,
                              id="pipeline-local-path-label"),
                    " ",
                    html.Span(id="pipeline-path-status", className="ms-1"),
                ], html_for="pipeline-local-path-input"),
                dbc.InputGroup([
                    dbc.Input(
                        id="pipeline-local-path-input",
                        type="text",
                        placeholder=_spec("pipeline-local-path-input").placeholder,
                    ),
                    dbc.Button(
                        [html.I(className="bi bi-folder2-open me-1"), "Browse"],
                        id="browse-pipeline-path",
                        color="secondary",
                        outline=True
                    )
                ]),
                _help("pipeline-local-path-input", id="pipeline-local-path-help"),
            ], md=4, id="pipeline-local-path-col", style={"display": "none"})
        ]),
        # Offline mode is toggled from the header (live, with immediate
        # effect and persistence) -- see the offline-mode-toggle switch and
        # the set_offline_mode callback.
        dbc.FormText(PIPELINE_SOURCE_NOTE, className="mt-2 d-block"),
    ], title="Pipeline Source")


def _database_settings_item():
    """Advanced: database notes (taxonomy is detected from the database)."""
    return dbc.AccordionItem([
        dbc.Row([
            dbc.Col([
                html.Div([
                    html.I(className="bi bi-info-circle text-info me-2"),
                    html.Span(
                        "Taxonomy mapping is handled automatically. "
                        "Databases are prepared in advance; set its folder in Species Identification Database above.",
                        className="text-muted small"
                    )
                ], className="mt-2"),
            ], md=12),
        ]),
    ], title="Database Settings")


def _number_col(widget, info_id, md):
    """A number field's column: label, input, help and tooltip."""
    return dbc.Col([
        _label(widget, info_id),
        _number(widget),
        _help(widget),
        _tooltip(widget, info_id),
    ], md=md)


def _switch_col(widget, info_id, md, badge_color=None):
    """A switch with its info icon (and badge) on one line, then its help
    and tooltip."""
    spec = _spec(widget)
    line = [_switch(widget, className="mt-3"), _info(info_id)]
    if spec.badge:
        line.append(dbc.Badge(spec.badge, color=badge_color, className="ms-2",
                              style={"fontSize": "0.65rem"}))
    return dbc.Col([
        html.Div(line, className="d-flex align-items-center"),
        _help(widget),
        _tooltip(widget, info_id),
    ], md=md)


def _processing_settings_item():
    """Advanced: run-level processing knobs."""
    # The run name moved to Essential Settings. The former "Check Interval"
    # field was retired in the round-5 audit (C1): real-time intake is
    # event-driven (watchPath) and the value reached only a logged legacy
    # parameter.
    return dbc.AccordionItem([
        dbc.Row([
            _number_col("realtime-timeout-minutes-input",
                        "realtime-timeout-minutes-info", 6),
            _number_col("max-file-age-input", "max-file-age-info", 6),
        ], className="mb-3"),
        dbc.Row([
            _number_col("min-reads-per-level-input", "min-reads-info", 6),
            _switch_col("memory-mapping-input", "memory-mapping-info", 6,
                        badge_color="success"),
        ], className="mb-3"),
        dbc.Row([
            _switch_col("enable-assembly-input", "enable-assembly-info", 6,
                        badge_color="warning"),
            dbc.Col([
                _label("assembler-input", "assembler-info"),
                # Miniasm was withdrawn on 2026-09-04, as fastp was from the
                # QC select: it writes no canonical output and has no bioconda
                # build for Apple Silicon. A config file may still request it.
                _select("assembler-input"),
                _help("assembler-input"),
                _tooltip("assembler-input", "assembler-info"),
            ], md=6)
        ]),
        dbc.Row([
            dbc.Col([
                _label("assembly-scope-input", "assembly-scope-info"),
                _select("assembly-scope-input"),
                _help("assembly-scope-input"),
                _tooltip("assembly-scope-input", "assembly-scope-info"),
            ], md=3),
            _number_col("assembly-min-depth-input", "assembly-min-depth-info", 3),
            _number_col("assembly-batch-interval-input",
                        "assembly-batch-interval-info", 3),
            _switch_col("assembly-allow-low-depth-input",
                        "assembly-allow-low-depth-info", 3),
        ], className="mt-3")
    ], title="Processing Settings")


def _read_filtering_item():
    """
    Advanced: amplicon-friendly overrides for the long-read defaults.

    Operators running V3-V4 / 16S / ITS amplicons (any read pile under 1 kb)
    need to relax the chopper / filtlong length filter or all reads are dropped
    at QC. See docs/audit-2026-04-29-short-amplicons.md for the rationale. The
    validation percent-identity field that used to live here moved to the
    Confirmation Testing card so all validation controls are together.
    """
    return dbc.AccordionItem([
        dbc.Alert(
            [
                html.I(className="bi bi-info-circle me-2"),
                html.Strong(READ_FILTERING_LEAD),
                READ_FILTERING_NOTE,
            ],
            color="light",
            className="small py-2 mb-3 border",
        ),
        # Row 1: chopper / filtlong length filters
        dbc.Row([
            _number_col("chopper-minlength-input", "chopper-minlength-info", 3),
            _number_col("chopper-quality-input", "chopper-quality-info", 3),
            _number_col("filtlong-minlength-input", "filtlong-minlength-info", 3),
            _number_col("chopper-maxlength-input", "chopper-maxlength-info", 3),
        ], className="mb-3"),
        # Row 2: kraken2 confidence + minimum hit groups
        dbc.Row([
            _number_col("kraken2-confidence-input", "kraken2-confidence-info", 6),
            _number_col("kraken2-hitgroups-input", "kraken2-hitgroups-info", 6),
        ]),
    ], title="Read Filtering")


def _analysis_options_item():
    """Advanced: optional pipeline outputs."""
    return dbc.AccordionItem([
        dbc.Row([
            dbc.Col([
                _label("qc-tool-input", "qc-tool-info"),
                _select("qc-tool-input"),
                _help("qc-tool-input"),
                _tooltip("qc-tool-input", "qc-tool-info"),
            ], md=4),
            dbc.Col([
                _switch("skip-nanoplot-input", className="mt-3"),
                _help("skip-nanoplot-input"),
            ], md=4),
            dbc.Col([
                _switch("kraken2-incremental-input", className="mt-3"),
                # The pipeline classifies incrementally whenever real-time
                # mode is set, so this switch decides only in batch mode
                # (round-5 drills, C3); sync_incremental_switch_to_mode
                # disables it, held on, in real time.
                _help("kraken2-incremental-input", id="kraken2-incremental-help"),
            ], md=4),
        ], className="mb-3"),
        _batch_chunking_row(),
        _analysis_output_rows(),
    ], title="Analysis Options")


def _batch_chunking_row():
    """The chunked-batch-classification switch of the Analysis Options card."""
    return dbc.Row([
        dbc.Col([
            _switch("batch-chunking-input", className="mt-1"),
            # The measured trade-off, so an operator can decide rather than
            # hand-edit config.yaml (docs/audit/time-to-first-result-2026-09-06.md).
            _help("batch-chunking-input", id="batch-chunking-help"),
        ], md=8),
    ], className="mb-3")


def _analysis_output_rows():
    """The optional-output toggles of the Analysis Options card."""
    return html.Div([
        dbc.Row([
            dbc.Col([
                _switch("enable-krona-input", className="mt-1"),
                _help("enable-krona-input"),
            ], md=4),
            dbc.Col([
                _switch("enable-nanopore-stats-input", className="mt-1"),
                _help("enable-nanopore-stats-input"),
            ], md=4),
        ]),
    ])


def _display_settings_item():
    """Advanced: dashboard refresh."""
    # "Alert Threshold (reads)" (danger_lower_limit) was removed on
    # 2026-08-14: it had no consumer while its tooltip claimed it changed
    # detection sensitivity. Alerting follows each watchlist entry's own
    # alert_threshold, edited in the Watchlist & Preparation tab.
    return dbc.AccordionItem([
        dbc.Row([
            _number_col("update-interval-input", "update-interval-info", 6),
        ])
    ], title="Display Settings")


def _performance_item():
    """Advanced: CPU cores and the dashboard port."""
    # "Clean temp files" (remove_temp_files) was removed on 2026-08-14:
    # nothing acted on it, and wiring it to Nextflow's cleanup would have
    # deleted work directories and broken -resume.
    return dbc.AccordionItem([
        dbc.Row([
            dbc.Col([
                _label("cores-input"),
                _number("cores-input"),
                _help("cores-input"),
            ], md=4),
            dbc.Col([
                _label("gui-port-input"),
                _number("gui-port-input"),
                _help("gui-port-input"),
            ], md=4),
        ])
    ], title="Performance")
