"""The rig of the Preparation browser tests (plan 4e Task 11).

No request leaves the machine, and nothing outside the test's folder is
written. Three kinds of fake stand in for the outside world:

- Fake executables on ``PATH`` (``FakeTools``): ``datasets`` (the genome
  fetch), ``makeblastdb`` and ``kraken2-inspect`` (the database index). Each
  is one small Python script that records every call in the control folder,
  can be held at its start until the test releases it, and then writes what
  the real tool writes: a zip holding ``ncbi_dataset/data/genomic.fna``, a
  BLAST database set (``.nhr``, ``.nin``, ``.nsq``) or the inspect listing of
  the fake Kraken2 database. Being executables, they reach every process the
  server starts, Dash's background workers (spawned processes) included, and
  everything between the subprocess and the genome cache is the
  application's own code: the temporary-name write, the FASTA validation,
  the BLAST build folder, the index builder and the mapper.
- In the server's own process (the end-to-end server runs in a thread of
  the test process): ``GenomeDownloadManager.get_kingdoms_batch`` answers
  "Viruses" for every taxid, so a fetch goes through ``datasets download
  virus genome`` and never through the NCBI or GTDB web services;
  ``_resolve_species_name`` answers without NCBI; the readiness stage's
  ``ReadinessChecker`` is ``ReadyChecker`` (no docker, nextflow or network
  probe); and ``requests`` refuses every request and records its URL
  (``PrepRig.network``), so a test can assert that nothing tried.
- The database is a folder with the three ``.k2d`` files and no
  ``inspect.txt``: the verify stage (and Scan Database's index build) asks
  the fake ``kraken2-inspect`` for the listing, which names every organism
  of the test's watchlist.

Dash's background workers run in spawned processes, which see the fake
executables and the environment but none of the in-process patches; the
tests only let a Dash worker run until it holds the preparation lock (held
in the fake ``kraken2-inspect``) or is refused by it, never into a genome
fetch.
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .watchlist_rig import small_list, watchlist_config

CONTROL_ENV = "NANOMETA_E2E_TOOLS"
TOOLS = ("datasets", "makeblastdb", "kraken2-inspect")
HOLD_TIMEOUT_S = 120

#: One script for the three tools; it dispatches on the name it was run by.
_SCRIPT = r'''#!{python}
"""A fake {tool} written by tests/e2e/preparation_rig.py: no network."""
import io
import json
import os
import sys
import time
import zipfile

CONTROL = os.environ["{env}"]
TOOL = os.path.basename(sys.argv[0])
ARGS = sys.argv[1:]
STAMP = "{{}}.{{}}.{{}}".format(TOOL, time.time_ns(), os.getpid())


def _put(folder, name, text):
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, "." + name)
    with open(tmp, "w") as handle:
        handle.write(text)
    os.replace(tmp, os.path.join(folder, name))


def _after(flag):
    return ARGS[ARGS.index(flag) + 1] if flag in ARGS else None


_put(os.path.join(CONTROL, "calls"), STAMP, json.dumps(ARGS))
if os.path.exists(os.path.join(CONTROL, "hold-" + TOOL)):
    deadline = time.monotonic() + {timeout}
    while not os.path.exists(os.path.join(CONTROL, "release-" + TOOL)):
        if time.monotonic() > deadline:
            sys.exit(3)
        time.sleep(0.05)

code = 0
if TOOL == "kraken2-inspect":
    with open(os.path.join(CONTROL, "inspect.txt")) as handle:
        listing = handle.read()
    try:
        sys.stdout.write(listing)
        sys.stdout.flush()
    except BrokenPipeError:            # the reader was ended (a Dash Cancel)
        code = 141
elif TOOL == "makeblastdb":
    out = _after("-out")
    for ext in (".nin", ".nsq", ".nhr"):
        with open(out + ext, "wb") as handle:
            handle.write(b"fake BLAST database file")
elif TOOL == "datasets":
    taxon, target = _after("taxon"), _after("--filename")
    try:
        with open(os.path.join(CONTROL, "datasets.json")) as handle:
            plan = json.load(handle)
    except (OSError, ValueError):
        plan = {{}}
    if taxon in plan.get("fail", []):
        code = 1
    else:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("ncbi_dataset/data/genomic.fna",
                             ">NC_E2E_{{}}.1 {{}} fake genome\n{{}}\n".format(
                                 taxon.replace(" ", "_"), taxon, "ACGT" * 250))
        data = buffer.getvalue()
        if taxon in plan.get("truncate", []):
            data = data[:len(data) // 2]       # a transfer cut off midway
        with open(target, "wb") as handle:
            handle.write(data)
else:
    code = 2
_put(os.path.join(CONTROL, "done"), STAMP, str(code))
sys.exit(code)
'''


class FakeTools:
    """The three fake executables and their control folder."""

    def __init__(self, root: Path):
        self.bin = root / "bin"
        self.control = root / "control"
        self.bin.mkdir(parents=True)
        self.control.mkdir(parents=True)
        for tool in TOOLS:
            path = self.bin / tool
            path.write_text(_SCRIPT.format(python=sys.executable, tool=tool,
                                           env=CONTROL_ENV,
                                           timeout=HOLD_TIMEOUT_S))
            path.chmod(0o755)

    def install(self, monkeypatch) -> "FakeTools":
        monkeypatch.setenv("PATH", f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv(CONTROL_ENV, str(self.control))
        return self

    def hold(self, tool: str) -> None:
        (self.control / f"release-{tool}").unlink(missing_ok=True)
        (self.control / f"hold-{tool}").touch()

    def release(self, tool: str) -> None:
        (self.control / f"release-{tool}").touch()

    def release_all(self) -> None:
        for tool in TOOLS:
            self.release(tool)

    def plan_datasets(self, *, fail: Iterable[str] = (),
                      truncate: Iterable[str] = ()) -> None:
        (self.control / "datasets.json").write_text(json.dumps(
            {"fail": list(fail), "truncate": list(truncate)}))

    def calls(self, tool: str) -> List[List[str]]:
        """Every call of ``tool`` so far, as its arguments, in start order."""
        folder = self.control / "calls"
        if not folder.is_dir():
            return []
        stamps = sorted((p for p in folder.iterdir()
                         if p.name.startswith(f"{tool}.")),
                        key=lambda p: int(p.name.split(".")[1]))
        return [json.loads(p.read_text()) for p in stamps]

    def finished(self, tool: str) -> int:
        folder = self.control / "done"
        return (sum(1 for p in folder.iterdir() if p.name.startswith(f"{tool}."))
                if folder.is_dir() else 0)

    def fetches_started(self) -> List[str]:
        """The genomes a fetch was started for: each genome's first
        ``datasets`` attempt asks by its taxid (later attempts by name)."""
        return [args[args.index("taxon") + 1] for args in self.calls("datasets")
                if "taxon" in args and args[args.index("taxon") + 1].isdigit()]


class ReadyChecker:
    """The readiness stage's checker: every check passed, nothing probed."""

    def check_readiness(self, *args, **kwargs):
        from nanometa_live.core.workflow.readiness_checker import ReadinessReport
        return ReadinessReport()


@dataclass
class Organism:
    name: str
    taxid: int
    enabled: bool = True

    def entry(self) -> Dict[str, Any]:
        return {"name": self.name, "taxid_ncbi": self.taxid,
                "threat_level": "high", "alert_threshold": 5}


def inspect_listing(organisms: Iterable[Organism]) -> str:
    """A kraken2-inspect listing naming each organism as a species."""
    rows = [(100.0, 1000, 0, "R", 1, "root"),
            (90.0, 900, 0, "D", 10239, "Viruses")]
    rows += [(1.0, 10, 10, "S", o.taxid, o.name) for o in organisms]
    return "".join(f"{p:6.2f}\t{c}\t{d}\t{r}\t{t}\t  {n}\n"
                   for p, c, d, r, t, n in rows)


class PrepRig:
    """Folders, configuration and fakes of one Preparation test."""

    def __init__(self, root: Path, results: Path, organisms: List[Organism],
                 monkeypatch, list_id: str = "prep_e2e",
                 extra: Optional[Dict[str, Any]] = None):
        from nanometa_live.core.taxonomy import live_mappings, taxid_mapping
        from nanometa_live.core.utils import genome_manager as gm
        from nanometa_live.core.workflow import readiness_checker

        self.root, self.organisms, self.list_id = root, organisms, list_id
        self.tools = FakeTools(root / "tools").install(monkeypatch)
        self.db = root / "databases" / "e2e_kraken_db"
        self.db.mkdir(parents=True)
        for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
            # Unique content: the database hash names the mapping files.
            (self.db / name).write_bytes(os.urandom(256))
        (self.tools.control / "inspect.txt").write_text(inspect_listing(organisms))
        self.config = watchlist_config(
            root, results, list_id,
            small_list("Preparation test list", [o.entry() for o in organisms]),
            extra={"kraken_db": str(self.db), "offline_mode": False,
                   **(extra or {})})
        self.data = Path(self.config["data_dir"])
        self.project = Path(self.config["project_dir"])
        self.data.mkdir(parents=True, exist_ok=True)
        # As the application's entry point sets them from the configuration.
        monkeypatch.setenv("NANOMETA_DATA_DIR", str(self.data))
        monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(self.project))

        self.network: List[str] = []

        def refuse(session, request, **_kw):
            import requests
            self.network.append(request.url)
            raise requests.exceptions.ConnectionError(
                f"no network in the end-to-end tests: {request.url}")

        import requests
        monkeypatch.setattr(requests.sessions.Session, "send", refuse)
        monkeypatch.setattr(gm.GenomeDownloadManager, "get_kingdoms_batch",
                            lambda self, taxids: {int(t): "Viruses" for t in taxids})
        monkeypatch.setattr(gm.GenomeDownloadManager, "_resolve_species_name",
                            lambda self, taxid: (f"Organism {taxid}", "Viruses"))
        monkeypatch.setattr(readiness_checker, "ReadinessChecker", ReadyChecker)
        # The process's live state starts empty and is the real one (the
        # autouse fixture of conftest.py answers None for the collection).
        monkeypatch.setattr(gm, "_genome_manager", None)
        monkeypatch.setattr(taxid_mapping, "get_mapping_collection",
                            lambda: taxid_mapping._mapping_collection)
        taxid_mapping.set_mapping_collection(None)
        taxid_mapping.set_database_index(None)
        live_mappings.forget_loaded_mappings()
        live_mappings._db_hash_memo.clear()

    @staticmethod
    def forget() -> None:
        """Clear what the process holds (the teardown)."""
        from nanometa_live.core.taxonomy import live_mappings, taxid_mapping
        taxid_mapping.set_mapping_collection(None)
        taxid_mapping.set_database_index(None)
        live_mappings.forget_loaded_mappings()
        live_mappings._db_hash_memo.clear()

    # --- what is on disk ------------------------------------------------ #

    @property
    def genomes_dir(self) -> Path:
        return self.data / "genomes"

    @property
    def blast_dir(self) -> Path:
        return self.data / "blast"

    @property
    def project_state(self) -> Path:
        return self.project / ".nanometa"

    def records(self) -> Dict[str, Any]:
        from nanometa_live.core.workflow.preparation_state import read_records
        return read_records(self.project_state)

    def records_text(self) -> Optional[str]:
        path = self.project_state / "preparation_results.json"
        return path.read_text() if path.exists() else None

    def holder(self):
        from nanometa_live.core.workflow.preparation_state import current_holder
        return current_holder(self.data)

    def cache_state(self) -> Dict[str, Any]:
        """Every file of the genome cache with its size, and the metadata."""
        files = {}
        for folder in (self.genomes_dir, self.blast_dir):
            if folder.is_dir():
                for path in sorted(folder.rglob("*")):
                    if path.is_file():
                        files[str(path.relative_to(self.data))] = path.stat().st_size
        meta = self.data / "genome_metadata.json"
        return {"files": files,
                "metadata": meta.read_text() if meta.exists() else None}

    def add_genome(self, taxid: int, name: str, *, blast: bool = True) -> None:
        """A genome written by another process: its FASTA, its BLAST
        database set and its metadata entry, as the genome manager writes
        them."""
        from nanometa_live.core.utils import genome_manager as gm
        self.genomes_dir.mkdir(parents=True, exist_ok=True)
        self.blast_dir.mkdir(parents=True, exist_ok=True)
        fasta = self.genomes_dir / f"{taxid}.fasta"
        fasta.write_text(f">NC_{taxid}.1 {name}\n{'ACGT' * 100}\n")
        if blast:
            for ext in (".nhr", ".nin", ".nsq"):
                (self.blast_dir / f"{taxid}.fasta{ext}").write_bytes(b"x")
        meta_file = self.data / "genome_metadata.json"
        metadata = json.loads(meta_file.read_text()) if meta_file.exists() else {}
        metadata[str(taxid)] = gm.GenomeMetadata(
            taxid=taxid, species_name=name, accession=f"NC_{taxid}.1",
            source="ncbi_virus", kingdom="Viruses", fasta_path=str(fasta),
            blast_db_path=str(self.blast_dir / f"{taxid}.fasta") if blast else None,
            file_size=fasta.stat().st_size).to_dict()
        meta_file.write_text(json.dumps(metadata))


def wait_for(predicate, timeout_s: float, what: str):
    deadline = time.monotonic() + timeout_s
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout_s} s waiting for {what}")
        time.sleep(0.05)
