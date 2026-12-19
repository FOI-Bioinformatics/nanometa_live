"""
Kraken utilities for Nanometa Live.

This module provides utility functions for working with Kraken2, including:
- Checking Kraken2 databases
- Parsing Kraken2 reports and output files
- Extracting taxonomic information from Kraken2 results
"""

import contextlib
import os
import logging
import subprocess
import shutil
import tempfile
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd


# Canonical list of files every Kraken2 database is expected to contain.
# Single source of truth - all DB-validity checks across the project must
# delegate to verify_kraken_db / check_kraken_db rather than redefining
# this list. Adding a new required file (e.g. accmap.k2d for some custom
# builds) only needs a single edit here.
KRAKEN_REQUIRED_FILES = ("hash.k2d", "opts.k2d", "taxo.k2d")


def check_kraken_db(db_path: str) -> Tuple[bool, List[str]]:
    """
    Validate a Kraken2 database directory.

    Returns a tuple of (is_valid, missing_files). The list is empty when
    the database passes; otherwise it contains the basenames of the
    expected files that were absent. Use this when the caller wants to
    format its own error message; use verify_kraken_db for a plain bool.

    The path is consumed as-is - callers are expected to have already
    normalised it via core.utils.path_utils.normalise_path. We do NOT
    expand "~" or strip whitespace here on the assumption that paths
    have already been canonicalised at config write/load time, so a
    failure here is informative ("really not on disk") rather than a
    silent unicode-vs-tilde mismatch.

    Args:
        db_path: Absolute path to the candidate Kraken2 database.

    Returns:
        (True, []) if all required files are present.
        (False, [...]) listing the missing basenames otherwise. Returns
        (False, list(KRAKEN_REQUIRED_FILES)) when db_path is empty or
        not a directory, so the caller can render a single uniform
        message regardless of the failure mode.
    """
    if not db_path or not os.path.isdir(db_path):
        return False, list(KRAKEN_REQUIRED_FILES)

    # A required file must also be non-empty: an interrupted copy leaves a
    # 0-byte hash.k2d that passes an existence check and fails only when
    # Kraken2 tries to load it mid-run.
    def _present(name: str) -> bool:
        p = os.path.join(db_path, name)
        try:
            return os.path.isfile(p) and os.path.getsize(p) > 0
        except OSError:
            return False

    missing = [name for name in KRAKEN_REQUIRED_FILES if not _present(name)]
    return (not missing), missing


def verify_kraken_db(db_path: str) -> bool:
    """
    Return True iff db_path is a valid Kraken2 database directory.

    Thin wrapper over check_kraken_db for callers that only care about
    pass/fail. Logs the missing files at WARNING level on failure so
    the cause shows up in the app log without the caller having to
    plumb the list through.
    """
    valid, missing = check_kraken_db(db_path)
    if not valid:
        logging.warning(
            "Kraken2 database invalid at %r: missing %s",
            db_path,
            ", ".join(missing),
        )
    return valid


def inspect_kraken_db(db_path: str, output_path: str = None) -> Tuple[bool, str]:
    """
    Run kraken2-inspect on a database to generate a report of its contents.

    Args:
        db_path: Path to the Kraken2 database
        output_path: Path to save the inspection report to (optional)

    Returns:
        Tuple of (success, message or output)
    """
    try:
        if not verify_kraken_db(db_path):
            return False, f"Invalid Kraken2 database at {db_path}"

        # Build the command
        cmd = ["kraken2-inspect", "--db", db_path]

        # If output path is provided, stream into a temporary file in the
        # same folder and rename it on success: every later index build
        # trusts an existing inspect.txt, so a failed or timed-out run must
        # leave no partial file behind.
        if output_path:
            _inspect_to_file(cmd, output_path)
            return True, f"Inspection report saved to {output_path}"
        else:
            # Otherwise, capture and return the output
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
                text=True,
                timeout=300,
            )
            return True, result.stdout

    except subprocess.CalledProcessError as e:
        return False, f"Error running kraken2-inspect: {e.stderr}"
    except subprocess.TimeoutExpired as e:
        return False, f"kraken2-inspect timed out after {e.timeout}s"
    except (FileNotFoundError, PermissionError, OSError) as e:
        return False, f"Cannot launch kraken2-inspect: {str(e)}"


def _inspect_to_file(cmd: List[str], output_path: str) -> None:
    """Run *cmd* with stdout in a temporary file, then rename it to *output_path*.

    On any failure the temporary file is removed and the exception re-raised,
    so *output_path* is either the complete output or left as it was.
    """
    folder = os.path.dirname(os.path.abspath(output_path))
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{os.path.basename(output_path)}.", suffix=".tmp", dir=folder
    )
    try:
        with os.fdopen(fd, "w") as f:
            subprocess.run(
                cmd, stdout=f, stderr=subprocess.PIPE, check=True, text=True,
                timeout=300,
            )
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, output_path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def ensure_inspect_file(db_path: str) -> Optional[str]:
    """
    Generate the inspect.txt file for a Kraken2 database if it does not exist.

    This ensures the inspect file is available for offline taxonomy index
    building without requiring network access.

    Args:
        db_path: Path to the Kraken2 database directory.

    Returns:
        Path to the inspect.txt file, or None if generation failed.
    """
    inspect_path = os.path.join(db_path, "inspect.txt")
    if os.path.exists(inspect_path):
        return inspect_path

    if not verify_kraken_db(db_path):
        logging.warning(f"Cannot generate inspect file: invalid database at {db_path}")
        return None

    if not shutil.which("kraken2-inspect"):
        logging.warning("kraken2-inspect not found in PATH, cannot generate inspect file")
        return None

    success, msg = inspect_kraken_db(db_path, inspect_path)
    if success:
        logging.info(f"Generated inspect file at {inspect_path}")
        return inspect_path
    else:
        logging.warning(f"Failed to generate inspect file: {msg}")
        return None


def parse_kraken_report(report_path: str) -> pd.DataFrame:
    """
    Parse a Kraken2 report file into a DataFrame.

    Args:
        report_path: Path to the Kraken2 report file

    Returns:
        DataFrame containing the parsed report
    """
    # Define column names for Kraken2 report format
    columns = ["percent", "cumulative_reads", "reads", "rank_code", "taxid", "name"]

    # Read the report file
    df = pd.read_csv(report_path, sep="\t", header=None, names=columns)

    # Clean up the name column (remove leading spaces)
    df["name"] = df["name"].str.strip()

    return df


def get_species_reads(
    report_df: pd.DataFrame, species_taxids: List[str]
) -> Dict[str, int]:
    """
    Extract read counts for specific species from a Kraken report DataFrame.

    Args:
        report_df: DataFrame containing parsed Kraken report
        species_taxids: List of taxonomic IDs to extract

    Returns:
        Dictionary mapping taxonomic IDs to read counts
    """
    result = {}

    # Filter for the specified taxids
    for taxid in species_taxids:
        matches = report_df[report_df["taxid"] == taxid]
        if not matches.empty:
            result[taxid] = int(matches.iloc[0]["reads"])
        else:
            result[taxid] = 0

    return result


def get_top_taxa(
    report_df: pd.DataFrame, rank_code: str = "S", n: int = 10
) -> pd.DataFrame:
    """
    Get the top taxa at a specific rank from a Kraken report DataFrame.

    Args:
        report_df: DataFrame containing parsed Kraken report
        rank_code: Rank code to filter by (S=species, G=genus, etc.)
        n: Number of top taxa to return

    Returns:
        DataFrame containing the top taxa
    """
    # Filter by rank code
    filtered = report_df[report_df["rank_code"] == rank_code]

    # Sort by read count (descending)
    sorted_df = filtered.sort_values("reads", ascending=False)

    # Return the top n
    return sorted_df.head(n)


def get_taxonomy_tree(
    report_df: pd.DataFrame, include_ranks: List[str] = None
) -> Dict[str, Any]:
    """
    Convert a Kraken report DataFrame into a hierarchical taxonomy tree.

    Args:
        report_df: DataFrame containing parsed Kraken report
        include_ranks: List of rank codes to include (None for all)

    Returns:
        Dictionary representing the taxonomy tree
    """
    # Initialize tree with root node
    tree = {"name": "root", "children": [], "reads": 0, "taxid": "1"}

    # Filter by rank if specified
    if include_ranks:
        filtered_df = report_df[report_df["rank_code"].isin(include_ranks)]
    else:
        filtered_df = report_df

    # Function to add a node to the tree
    def add_node(parent, node_data, level):
        if level == 0:
            parent["children"].append(node_data)
            return

        # Find the last child at each level
        if not parent["children"]:
            # No children yet, create a placeholder
            parent["children"].append(
                {"name": "unclassified", "children": [], "reads": 0, "taxid": "0"}
            )

        # Add to the last child
        add_node(parent["children"][-1], node_data, level - 1)

    # Add each row to the tree - pre-extract data for faster iteration
    names = filtered_df["name"].tolist()
    taxids = filtered_df["taxid"].astype(str).tolist()
    reads_vals = filtered_df["reads"].astype(int).tolist()

    for name, taxid, reads in zip(names, taxids, reads_vals):
        # Determine the level from the name (count leading spaces and divide by 2)
        level = (len(name) - len(name.lstrip())) // 2

        # Create node data
        node_data = {
            "name": name.strip(),
            "taxid": taxid,
            "reads": reads,
            "children": [],
        }

        # Add to tree
        add_node(tree, node_data, level)

    return tree


def extract_classification_stats(report_df: pd.DataFrame) -> Dict[str, int]:
    """
    Extract basic classification statistics from a Kraken report DataFrame.

    Args:
        report_df: DataFrame containing parsed Kraken report

    Returns:
        Dictionary with classification statistics
    """
    # First row should be unclassified
    unclassified = 0
    total = 0

    # Find unclassified row (usually has taxid=0)
    unclassified_row = report_df[report_df["taxid"] == 0]
    if not unclassified_row.empty:
        unclassified = int(unclassified_row.iloc[0]["reads"])

    # Calculate total reads
    total = int(report_df["reads"].sum())

    # Calculate classified reads
    classified = total - unclassified

    return {
        "total_reads": total,
        "classified_reads": classified,
        "unclassified_reads": unclassified,
        "classification_rate": classified / total if total > 0 else 0,
    }
