"""What the on-demand validation tests share: a results folder, an
installation and a ``nextflow`` on PATH that runs nothing.

The fake is a real process started by the validator's own code: it records
its command, folder, environment and the genome list it was handed, then does
what ``FAKE_NEXTFLOW_MODE`` says:

- ``ok`` publishes ``validation/validation_results.json`` as nanometanf's
  aggregation writes it (and the alignments of a minimap2 check) with the
  figures of ``Rig.publishes``, carrying over the other organisms of
  ``--validation_previous_aggregate``, and exits 0;
- ``empty`` exits 0 and publishes nothing;
- ``fail`` writes to its error output and exits 1;
- ``hang`` starts a child of its own and waits;
- ``stubborn`` does the same and ignores SIGTERM, as its child does.

A task the pipeline ignored (``Rig.ignores``) leaves the marker that
nanometanf's ``nanometanf_lost_input_marker.sh`` writes, in any mode.

No test of these reaches the network: ``Rig.web`` answers every HTTP request
of the process, as NCBI and GTDB would.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlsplit

import requests

from nanometa_live.core.taxonomy import taxonomy_api
from nanometa_live.core.utils.genome_manager import GenomeDownloadManager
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
(record / f"started-{os.getpid()}").write_text(
    f"{os.getpid()} {child.pid if child else ''}")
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
for n, (stage, sample, taxid) in enumerate(
        json.loads(os.environ.get("FAKE_NEXTFLOW_IGNORED", "[]"))):
    markers = Path(given("--outdir")) / "pipeline_info" / "lost_inputs"
    markers.mkdir(parents=True, exist_ok=True)
    work = f"{given('-work-dir')}/ab/{os.getpid()}{n}"
    files = [f"{work}/{sample}_taxid{taxid}.fastq.gz"] if taxid else []
    (markers / f"{stage}.{sample}.{os.getpid()}{n}.json").write_text(json.dumps({
        "stage": stage, "process": f"VALIDATION_ONLY:VALIDATION:{stage}",
        "sample": sample, "batch_id": "", "attempt": 1, "exit_status": 1,
        "input_files": files, "work_dir": work,
        "written_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))
if mode == "ok":
    method = given("--validation_method")
    out = Path(given("--outdir")) / "validation"
    out.mkdir(parents=True, exist_ok=True)
    entries = {}
    # The aggregation names an organism by its species row in the reports.
    species = {}
    for report in Path(given("--kraken2_output_dir")).glob("*.report.txt"):
        for line in report.read_text().splitlines():
            row = [cell.strip() for cell in line.split("\t")]
            if len(row) >= 6 and row[3] == "S":
                species.setdefault(row[4], row[5])
    for sample, (reads, hits) in json.loads(os.environ.get(
            "FAKE_NEXTFLOW_FIGURES",
            '{"barcode01": [200, 180], "barcode02": [40, 10]}')).items():
        entries[sample] = {}
        for taxid in given("--taxids_to_validate").split(","):
            # The fields of AGGREGATE_VALIDATION_RESULTS.
            entry = {
                "taxid": int(taxid), "species": species.get(taxid, ""),
                "validation_method": "minimap2" if method == "minimap2" else "blast",
                "kraken_reads": reads, "extracted_reads": reads,
                "hit_rate": hits / reads, "avg_identity": 97.5,
                "avg_coverage": 0.9, "validation_status": "confirmed"}
            if method == "minimap2":
                entry.update(mapped_reads=hits, avg_mapq=60.0)
            else:
                entry.update(blast_hits=hits)
            if method == "both":
                entry.update(
                    minimap2_mapped=hits, minimap2_hit_rate=hits / reads,
                    minimap2_identity=96.5, minimap2_status="confirmed")
            if method != "blast":
                # One read of 500 bases after the other on a 100 kb genome.
                paf = out / "minimap2" / f"{sample}_taxid{taxid}.paf"
                paf.parent.mkdir(exist_ok=True)
                paf.write_text("".join("\t".join(map(str, (
                    f"r{i}", 500, 0, 500, "+", "NZ_1", 100000, i * 500,
                    i * 500 + 500, 490, 500, 60))) + "\n" for i in range(hits)))
            entries[sample][taxid] = entry
    # nanometanf 1.12.1 carries the earlier aggregate's other organisms over.
    checked = set(given("--taxids_to_validate").split(","))
    if "--validation_previous_aggregate" in argv:
        earlier = json.loads(Path(given("--validation_previous_aggregate"))
                             .read_text()).get("results", {})
        for sample, held in earlier.items():
            for taxid, entry in held.items():
                if taxid not in checked:
                    entries.setdefault(sample, {}).setdefault(taxid, entry)
    (out / "validation_results.json").write_text(json.dumps(
        {"validation_method": method, "results": entries}))
'''


class Web:
    """NCBI's taxonomy and GTDB's search, as far as a genome lookup asks
    them. Both know nothing until a test fills them in; ``asked`` holds every
    request's host, path and parameters, and another host is an error."""

    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.asked: List[Dict[str, Any]] = []
        #: What NCBI's search answers per term: (taxid, scientific name,
        #: superkingdom).
        self.ncbi: Dict[str, Any] = {}
        #: What GTDB's search answers: (accession, species) per row.
        self.gtdb: List[Any] = []
        monkeypatch.setattr(requests.Session, "send", self._send)
        monkeypatch.setattr(taxonomy_api, "_ncbi_client", taxonomy_api.NCBIClient(
            cache=taxonomy_api.TaxonomyCache(tmp_path / "taxonomy"),
            api_key=None))
        for owner, name in (
                (taxonomy_api.TaxonomyAPIClient, "_circuit_failures"),
                (taxonomy_api.TaxonomyAPIClient, "_circuit_open"),
                (taxonomy_api.TaxonomyAPIClient, "_circuit_last_reason"),
                (GenomeDownloadManager, "_host_failures"),
                (GenomeDownloadManager, "_host_open")):
            monkeypatch.setattr(owner, name, {})

    def numbers(self) -> set:
        """Every number an NCBI address was asked about."""
        return {int(word) for one in self.asked if "ncbi" in one["host"]
                for word in (*one["params"].get("id", "").split(","),
                             one["path"].rsplit("/", 1)[-1]) if word.isdigit()}

    def names(self, host: str) -> List[str]:
        """What a host's search was asked for."""
        return [one["params"][key] for one in self.asked if host in one["host"]
                for key in ("term", "search") if key in one["params"]]

    def _send(self, request, **_kwargs):
        parts = urlsplit(request.url)
        params = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.asked.append({"host": parts.hostname, "path": parts.path,
                           "params": params})
        response = requests.Response()
        response.status_code, response.url = 200, request.url
        response.encoding = "utf-8"
        response._content = self._answer(parts, params).encode()
        return response

    def _answer(self, parts, params) -> str:
        if parts.hostname == "api.gtdb.ecogenomic.org":
            return json.dumps({"rows": [
                {"gid": f"RS_{accession}", "isGtdbSpeciesRep": True,
                 "gtdbTaxonomy": f"d__Bacteria; p__P; g__G; s__{species}"}
                for accession, species in self.gtdb]})
        if parts.hostname == "api.ncbi.nlm.nih.gov":
            return json.dumps({"reports": []})
        assert parts.hostname == "eutils.ncbi.nlm.nih.gov", parts.hostname
        if parts.path.endswith("esearch.fcgi"):
            term = params["term"].replace("[Scientific Name]", "").strip('"')
            hit = self.ncbi.get(term)
            return json.dumps(
                {"esearchresult": {"idlist": [str(hit[0])] if hit else []}})
        known = {str(hit[0]): hit for hit in self.ncbi.values()}
        if parts.path.endswith("esummary.fcgi"):
            return json.dumps({"result": {
                number: {"scientificname": hit[1], "rank": "species"}
                for number, hit in known.items() if number == params["id"]}})
        return "<TaxaSet>" + "".join(
            f"<Taxon><TaxId>{number}</TaxId><LineageEx><Taxon>"
            f"<ScientificName>{known[number][2]}</ScientificName>"
            "<Rank>superkingdom</Rank></Taxon></LineageEx></Taxon>"
            for number in params["id"].split(",") if number in known
        ) + "</TaxaSet>"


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
        self.web = Web(tmp_path, monkeypatch)

    def mode(self, name: str) -> None:
        self.monkeypatch.setenv("FAKE_NEXTFLOW_MODE", name)

    def publishes(self, **figures) -> None:
        """(reads checked, reads confirmed) per sample of the next launches."""
        self.monkeypatch.setenv("FAKE_NEXTFLOW_FIGURES", json.dumps(figures))

    def ignores(self, *tasks) -> None:
        """The (stage, sample, taxid) of the tasks that fail and are ignored."""
        self.monkeypatch.setenv("FAKE_NEXTFLOW_IGNORED", json.dumps(tasks))

    def genome(self, number: int, name: Optional[str] = "Francisella tularensis",
               **record) -> Path:
        """A genome in the shared cache, recorded as the preparation records
        one it fetched for ``name``; None records nothing."""
        path = self.data / "genomes" / f"{number}.fasta"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f">{name}\nACGTACGT\n")
        if name is not None:
            metadata = self.data / "genome_metadata.json"
            held = json.loads(metadata.read_text()) if metadata.exists() else {}
            held[str(number)] = {
                "taxid": number, "species_name": name, "accession": "GCF_1",
                "source": "gtdb", "kingdom": "Bacteria",
                "fasta_path": str(path), **record}
            metadata.write_text(json.dumps(held))
        return path

    def blast_result(self, sample: str, taxid: int, age_s: float = 0) -> None:
        """A BLAST result of the pair on disk, ``age_s`` old."""
        path = (self.results / "validation" / "blast"
                / f"{sample}_taxid{taxid}.blast.tsv")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "read1\tNZ_1\t98.0\t500\t0\t0\t1\t500\t1\t500\t1e-50\t900\n")
        then = time.time() - age_s
        os.utime(path, (then, then))

    def minimap2_result(self, sample: str, taxid: int,
                        identity: float = 97.0) -> None:
        path = (self.results / "validation" / "minimap2"
                / f"{sample}_taxid{taxid}.minimap2_stats.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "sample_id": sample, "taxid": taxid, "total_reads": 50,
            "mapped_reads": 45, "hit_rate": 0.9, "avg_identity": identity,
            "avg_coverage": 0.9, "avg_mapq": 60.0}))

    def classified(self, sample: str = "barcode01") -> None:
        (self.results / "kraken2" / f"{sample}.kraken2.classified.fastq.gz"
         ).write_bytes(b"\x1f\x8b")

    def aggregate(self, results: Optional[Dict[str, Any]] = None
                  ) -> Optional[Dict[str, Any]]:
        """The ``results`` of the run's validation aggregate, written first
        when given."""
        path = self.results / "validation" / "validation_results.json"
        if results is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"results": results}))
        return (json.loads(path.read_text())["results"]
                if path.exists() else None)

    def checks(self) -> List[str]:
        """The taxids of the checks recorded as made (``checks.tsv``)."""
        path = self.results / "on_demand_validation" / "checks.tsv"
        if not path.exists():
            return []
        return [line.split("\t")[2] for line in
                path.read_text().splitlines()[1:] if line.strip()]

    def launch(self) -> Optional[Dict[str, Any]]:
        path = self.fake / "launch.json"
        return json.loads(path.read_text()) if path.exists() else None

    def left(self) -> List[int]:
        """The processes of this rig's launches that still run."""
        import psutil
        found = []
        for record in self.fake.glob("started-*"):
            for pid in map(int, record.read_text().split()):
                try:
                    process = psutil.Process(pid)
                    if (process.status() != psutil.STATUS_ZOMBIE
                            # not a later process given the same number
                            and process.create_time()
                            <= record.stat().st_mtime + 1):
                        found.append(pid)
                except psutil.NoSuchProcess:
                    continue
        return found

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
