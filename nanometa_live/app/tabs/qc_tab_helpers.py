"""
Pure helpers for the QC tab.

The measurement helpers the QC view models are built from
(``aggregate_fastp_read_stats``, ``fastp_quality_rates``, ``read_set_note``,
``qc_guidance_issues``, ``seqkit_plot_rows``), the amplicon-mode heuristic,
and ``build_qc_figures``, which draws the four processing charts from the
charts view (``viewmodels/qc_charts.py``). The other QC components are
rendered from their views in ``qc_render.py``.
"""

import textwrap

import plotly.express as px


def aggregate_fastp_read_stats(summaries: list) -> dict:
    """Weighted read statistics over a list of fastp ``summary`` dicts.

    Each summary has ``before_filtering`` / ``after_filtering`` blocks with
    ``total_reads``, ``total_bases``, a mean read length and ``gc_content``.
    Mean length is total bases over total reads (exact); when a block lacks
    ``total_bases`` it is estimated from the block's mean length
    (``read1_mean_length``, or ``read_length_mean`` as some writers name it).
    GC is a per-base figure and is weighted by bases; a simple mean of the
    per-file values let a 10-read file count as much as a 10,000-read one.

    Returns ``{"mean_length", "mean_length_before", "gc_content"}`` where the
    "before" and GC values are ``None`` when unavailable.
    """
    def _bases(block):
        bases = block.get("total_bases")
        if bases:
            return float(bases)
        mean_len = block.get("read1_mean_length", block.get("read_length_mean", 0)) or 0
        return float(mean_len) * float(block.get("total_reads", 0) or 0)

    reads_after = reads_before = 0
    bases_after = bases_before = 0.0
    gc_weighted = gc_weight = 0.0

    for summary in summaries:
        before = summary.get("before_filtering", {})
        after = summary.get("after_filtering", {})

        reads_before += before.get("total_reads", 0) or 0
        reads_after += after.get("total_reads", 0) or 0
        b_before = _bases(before)
        b_after = _bases(after)
        bases_before += b_before
        bases_after += b_after

        gc = after.get("gc_content", 0) or 0
        if gc > 0 and b_after > 0:
            gc_weighted += gc * 100 * b_after  # fraction -> percentage
            gc_weight += b_after

    return {
        "mean_length": (bases_after / reads_after) if reads_after > 0 else 0.0,
        "mean_length_before": (bases_before / reads_before) if reads_before > 0 else None,
        "gc_content": (gc_weighted / gc_weight) if gc_weight > 0 else None,
    }


#: The charts' shared plotly layout.
_QC_LAYOUT = dict(
    template="nanometa",
    height=350,
    margin=dict(l=50, r=30, t=50, b=60),
    font=dict(family="Arial, sans-serif", size=12),
    title_font=dict(size=14, color="#374151"),
    hovermode="x unified",
)
#: The colour of the reads charts and of the base-pair charts.
_READS_COLOUR, _BASES_COLOUR = "#0d6efd", "#198754"


def wrapped_annotation(text: str, width: int = 55) -> str:
    """``text`` broken into lines for a chart's annotation (plotly does not
    wrap one); joined with spaces in place of ``<br>`` it is ``text``."""
    return "<br>".join(textwrap.wrap(text, width)) or text


def _message_figure(make, title: str, message: str):
    """A chart without a series, titled, with ``message`` at its centre."""
    fig = make(title=title)
    fig.add_annotation(text=wrapped_annotation(message), showarrow=False,
                       xref="paper", yref="paper", x=0.5, y=0.5)
    fig.update_layout(**_QC_LAYOUT)
    return fig


def _line_figure(title, x, y, colour, fill, hover, y_title):
    fig = px.line(x=x, y=y, title=title)
    fig.update_traces(line=dict(color=colour, width=2.5), fill="tozeroy",
                      fillcolor=fill, hovertemplate=hover)
    fig.update_layout(**_QC_LAYOUT, xaxis_title="Processing Time",
                      yaxis_title=y_title, yaxis_tickformat=",")
    return fig


def _bar_figure(title, x, y, colour, hover, y_title):
    fig = px.bar(x=x, y=y, title=title)
    fig.update_traces(marker_color=colour, marker_line_width=0,
                      hovertemplate=hover)
    fig.update_layout(**_QC_LAYOUT, xaxis_title="Sample", yaxis_title=y_title,
                      yaxis_tickformat=",", xaxis_type="category", bargap=0.3)
    return fig


def build_qc_figures(charts) -> list:
    """The four QC figures of a ``QcCharts`` view: cumulative sequences and
    cumulative base pairs over the samples' file times, sequences and base
    pairs per sample (bars labelled with each sample's display name).

    The titles are the view's ``CHART_TITLES``. A chart set that is not
    ``ok`` draws four charts holding the view's message; base pairs that
    were not measured (C1) draw no bars and state the view's ``bases_note``.
    """
    from nanometa_live.viewmodels.qc_charts import CHART_TITLES, STATE_OK

    makers = (px.line, px.line, px.bar, px.bar)
    if charts.state != STATE_OK:
        return [_message_figure(make, title, charts.message)
                for make, title in zip(makers, CHART_TITLES)]
    times = [p.at_text for p in charts.points]
    names = [b.display_name for b in charts.bars]
    figures = [
        _line_figure(CHART_TITLES[0], times,
                     [p.cumul_reads for p in charts.points], _READS_COLOUR,
                     "rgba(13, 110, 253, 0.08)",
                     "Sequences: %{y:,.0f}<extra></extra>",
                     "Cumulative Sequences"),
        None,
        _bar_figure(CHART_TITLES[2], names, [b.reads for b in charts.bars],
                    _READS_COLOUR,
                    "<b>%{x}</b><br>Sequences: %{y:,.0f}<extra></extra>",
                    "Sequences"),
        None,
    ]
    if charts.bases_note is not None:
        figures[1] = _message_figure(px.line, CHART_TITLES[1], charts.bases_note)
        figures[3] = _message_figure(px.bar, CHART_TITLES[3], charts.bases_note)
        return figures
    figures[1] = _line_figure(
        CHART_TITLES[1], times, [p.cumul_bases for p in charts.points],
        _BASES_COLOUR, "rgba(25, 135, 84, 0.08)",
        "Bases: %{y:,.0f}<extra></extra>", "Cumulative Base Pairs")
    figures[3] = _bar_figure(
        CHART_TITLES[3], names, [b.bases for b in charts.bars], _BASES_COLOUR,
        "<b>%{x}</b><br>Base pairs: %{y:,.0f}<extra></extra>", "Base Pairs")
    return figures


def _is_amplicon_mode(config) -> bool:
    """Detect whether the operator has configured amplicon-friendly filters.

    Heuristic: when ``chopper_minlength`` or ``filtlong_min_length`` is
    set to an explicit numeric value below 500 bp, the run targets
    short amplicons (V3-V4 ~460 bp, ITS, custom designs). Long-read
    defaults are 1000. The QC bands relax to match -- short ONT reads
    carry proportionally more end-of-read low-quality bases, so
    legitimate amplicon runs show Q30 and classification rates lower
    than long-read runs.

    Conservative on missing or garbage values: only returns True when
    a numeric value below 500 is present in the config. ``None`` and
    invalid strings keep long-read mode on.

    See docs/audit-2026-04-29-short-amplicons.md for the full audit and
    the recommended config preset.
    """
    if not config:
        return False
    for key in ("chopper_minlength", "filtlong_min_length"):
        raw = config.get(key)
        if raw is None or raw == "":
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value < 500:
            return True
    return False


def read_set_note(seqkit_reads, kraken_reads):
    """(caption, mismatch) naming the reads the SeqKit cards describe.

    SeqKit's merged statistics and the Kraken2 report are written by
    different processes on different cadences, so on a live or interrupted
    run they can describe different sets of reads: at the Barcelona exercise
    63.9 Mb of bases sat beside 76,642 classified reads (834 bp a read) and a
    mean length of 1,282 bp. ``mismatch`` is None when either count is zero
    or the two agree within 1% (at least 10 reads).
    """
    caption = f"Based on {seqkit_reads:,} reads measured by SeqKit"
    if not seqkit_reads or not kraken_reads:
        return caption, None
    if abs(seqkit_reads - kraken_reads) <= max(10, 0.01 * kraken_reads):
        return caption, None
    return caption, (
        f"Kraken2 processed {kraken_reads:,} reads (classified and "
        "unclassified). The two counts come from different files and do not "
        "describe the same set of reads."
    )


def qc_guidance_issues(pre_filter, passed, classified, total_classified_input):
    """The QC guidance banner's issues and whether they need action.

    ``pre_filter`` is the read count BEFORE filtering, or None when the read
    filter records none (chopper, filtlong): a pass rate is judged only when
    it was measured. The callback used to divide filtered counts by each
    other, or by nothing, and told every sample of a NanoPlot-only run to
    re-sequence (live test 2026-11-24). Returns ``(issues, is_action)``.
    """
    issues = []
    is_action = False
    if pre_filter:
        pass_rate = min(passed / pre_filter * 100, 100.0)
        if pass_rate < 60:
            issues.append(
                "Pass rate is below 60% - consider checking flow cell health "
                "and sample quality. Re-sequencing may be needed for reliable results."
            )
            is_action = True
        elif pass_rate < 75:
            issues.append(
                "Pass rate is moderate. Results are usable but quality could be improved."
            )

    classification_rate = (
        classified / total_classified_input * 100 if total_classified_input else 0
    )
    if classification_rate < 40 and total_classified_input > 100:
        issues.append(
            "Less than 40% of sequences could be identified. This may indicate "
            "the sample contains organisms not in the database, or that sequencing "
            "quality is limiting identification."
        )
        is_action = True

    sequenced = pre_filter or passed or total_classified_input
    if 0 < sequenced < 1000:
        issues.append(
            "Fewer than 1,000 total sequences. Continue sequencing for "
            "more reliable results, especially for low-abundance organisms."
        )
    return issues, is_action


def seqkit_plot_rows(seqkit_df, seqkit_dir):
    """QC plot rows from seqkit stats: one per sample with reads.

    The sample name comes from the loader's ``sample`` column (a name with
    dots, "run.2", was cut to "run" by splitting the file name), and the
    time is the sample's seqkit file mtime -- ``datetime.now()`` put every
    sample at one instant on the cumulative-over-time plots. Falls back to
    the sample's batch_stats directory, then to now.
    """
    import os
    from datetime import datetime

    rows = []
    for rec in seqkit_df.to_dict("records"):
        sample = rec.get("sample")
        if not isinstance(sample, str) or not sample:
            sample = os.path.basename(str(rec.get("file", "unknown")))
            for suffix in (".fastq.gz", ".fq.gz", ".fastq", ".fq", ".tsv"):
                if sample.endswith(suffix):
                    sample = sample[: -len(suffix)]
                    break
        reads = int(rec.get("num_seqs", 0) or 0)
        if reads <= 0:
            continue
        when = None
        for candidate in (os.path.join(seqkit_dir, f"{sample}.tsv"),
                          os.path.join(seqkit_dir, sample, "batch_stats")):
            try:
                when = datetime.fromtimestamp(os.stat(candidate).st_mtime)
                break
            except OSError:
                continue
        rows.append({
            "Sample": sample,
            "Time": when or datetime.now(),
            "Reads": reads,
            "Bp": int(rec.get("sum_len", 0) or 0),
        })
    return rows


def fastp_quality_rates(payloads):
    """Base-weighted Q20 %, Q30 % and GC % over fastp payloads (after filtering).

    One computation for the Base Quality card and the QC export: the export
    read keys the loader does not produce and wrote "N/A" beside the card's
    values. A rate is None when no payload records its fields.
    """
    total_bases = q20 = q30 = gc_weighted = gc_weight = 0.0
    saw_q = False
    for payload in payloads or []:
        after = (payload or {}).get("summary", {}).get("after_filtering", {})
        bases = float(after.get("total_bases", 0) or 0)
        total_bases += bases
        if "q20_bases" in after or "q30_bases" in after:
            saw_q = True
        q20 += float(after.get("q20_bases", 0) or 0)
        q30 += float(after.get("q30_bases", 0) or 0)
        gc = after.get("gc_content")
        if gc and bases:
            gc_weighted += float(gc) * bases
            gc_weight += bases
    return {
        "total_bases": int(total_bases),
        "q20": q20 / total_bases * 100 if total_bases and saw_q else None,
        "q30": q30 / total_bases * 100 if total_bases and saw_q else None,
        "gc": gc_weighted / gc_weight * 100 if gc_weight else None,
    }
