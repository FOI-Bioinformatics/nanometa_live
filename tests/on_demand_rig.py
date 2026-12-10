"""What the on-demand validation tests share: a results folder, an
installation and a ``nextflow`` on PATH that runs nothing.

The fake is a real process started by the validator's own code: it records
its command, folder, environment and the genome list it was handed, then does
what ``FAKE_NEXTFLOW_MODE`` says:

- ``ok`` publishes ``validation/validation_results.json`` and exits 0;
- ``empty`` exits 0 and publishes nothing;
- ``fail`` writes to its error output and exits 1;
- ``hang`` starts a child of its own and waits;
- ``stubborn`` does the same and ignores SIGTERM, as its child does.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from nanometa_live.core.workflow import validation_lock as vl
from nanometa_live.core.workflow.on_demand_validator import (
    OnDemandValidator, ValidationTarget)

FAKE = r'''
import json, os, signal, subprocess, sys, time
from pathlib import Path
argv = sys.argv[1:]
record = Path(os.environ["FAKE_NEXTFLOW_DIR"])
mode = os.environ.get("FAKE_NEXTFLOW_MODE", "ok")
given = lambda name: argv[argv.index(name) + 1]
genomes = json.loads(Path(given("--pathogen_genomes")).read_text())
if mode == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = None
if mode in ("hang", "stubborn"):
    child = subprocess.Popen(["sleep", "300"])   # inherits an ignored signal
done = record / "launch.json.tmp"
done.write_text(json.dumps({
    "argv": argv, "cwd": os.getcwd(), "pid": os.getpid(),
    "pgid": os.getpgid(0), "sid": os.getsid(0), "env": dict(os.environ),
    "genomes": genomes, "child": child.pid if child else None}))
done.replace(record / "launch.json")
if child is not None:
    time.sleep(300)
if mode == "fail":
    print("stdout of the run")
    print("the pipeline broke", file=sys.stderr)
    sys.exit(1)
if mode == "ok":
    method = given("--validation_method")
    entries = {}
    for sample, reads, hits in (("barcode01", 200, 180), ("barcode02", 40, 10)):
        entries[sample] = {}
        for n, taxid in enumerate(given("--taxids_to_validate").split(",")):
            entries[sample][taxid] = {
                "taxid": int(taxid), "species": "published",
                "validation_method": method, "kraken_reads": reads,
                "extracted_reads": reads, "blast_hits": hits,
                "mapped_reads": hits, "hit_rate": hits / reads,
                "avg_identity": 97.5, "avg_coverage": 0.9,
                "validation_status": "confirmed"}
    out = Path(given("--outdir")) / "validation"
    out.mkdir(parents=True, exist_ok=True)
    (out / "validation_results.json").write_text(json.dumps(
        {"validation_method": method, "results": entries}))
'''


class Rig:
    """One installation with one results folder."""

    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.data = tmp_path / "data"
        self.results = tmp_path / "results"
        self.input = tmp_path / "input"
        self.fake = tmp_path / "fake"
        self.monkeypatch = monkeypatch
        bin_dir = tmp_path / "bin"
        for folder in (self.data, self.input, self.fake, bin_dir,
                       self.results / "kraken2"):
            folder.mkdir(parents=True)
        (tmp_path / "pipeline").mkdir()
        (self.input / "barcode01.fastq").write_text("@r1\nACGT\n+\nIIII\n")
        (self.fake / "nextflow.py").write_text(FAKE)
        launcher = bin_dir / "nextflow"
        launcher.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{self.fake}/nextflow.py" "$@"\n')
        launcher.chmod(0o755)
        monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
        monkeypatch.setenv("FAKE_NEXTFLOW_DIR", str(self.fake))
        self.mode("ok")
        self.config: Dict[str, Any] = {
            "pipeline_source": str(tmp_path / "pipeline"),
            "pipeline_profile": "conda",
            "data_dir": str(self.data),
            "results_output_directory": str(self.results),
            "max_cpus": 6,
        }
        self.said: List[str] = []

    def mode(self, name: str) -> None:
        self.monkeypatch.setenv("FAKE_NEXTFLOW_MODE", name)

    def genome(self, number: int, name: str = "x") -> Path:
        path = self.data / "genomes" / f"{number}.fasta"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f">{name}\nACGTACGT\n")
        return path

    def classified(self, sample: str = "barcode01") -> None:
        (self.results / "kraken2" / f"{sample}.kraken2.classified.fastq.gz"
         ).write_bytes(b"\x1f\x8b")

    def cumulative(self, mapping: Optional[Dict[str, str]] = None):
        path = self.results / "on_demand_validation" / "pathogen_genomes.json"
        if mapping is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(mapping))
        return json.loads(path.read_text()) if path.exists() else None

    def launch(self) -> Optional[Dict[str, Any]]:
        path = self.fake / "launch.json"
        return json.loads(path.read_text()) if path.exists() else None

    def flag(self, name: str) -> str:
        argv = self.launch()["argv"]
        return argv[argv.index(name) + 1]

    def failure_logs(self) -> List[Path]:
        return sorted((self.results / "logs").glob("on_demand_validation_*.log"))

    def validator(self, manager=None, **kwargs) -> OnDemandValidator:
        kwargs.setdefault("input_dir", str(self.input))
        kwargs.setdefault("taxids_are_ncbi", True)
        return OnDemandValidator(str(self.results), cache_dir=str(self.data),
                                 genome_manager=manager, **kwargs)

    def validate(self, target: Optional[ValidationTarget] = None, *,
                 manager=None, cancelled=lambda: False, holder="v2",
                 config=None, **kwargs):
        target = target or ValidationTarget(263, "Francisella tularensis",
                                            "blast")
        validator = self.validator(manager, **kwargs)
        with vl.validation_lock(self.data, holder=holder,
                                organism=target.name) as held:
            return validator.validate(
                target, self.config if config is None else config, held=held,
                cancelled=cancelled, say=self.said.append)
