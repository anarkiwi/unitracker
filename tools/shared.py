"""What the tools share: tunes by path, HVSC name or tune list."""

import argparse
import csv
import json
import hashlib
import re
from pathlib import Path

from pypsid import SidFormatError, parse_sid_header
from pysidtracker import find_format
from pysidtracker.jobs import imap
from pysidtracker.errors import SidError

from tqdm import tqdm
from unitracker.lift.goattracker2 import core_of_sid

ROOT = Path(__file__).resolve().parents[1]
REFERENCES = (
    "MUSICIANS/C/Cadaver/Metal_Warrior_Title_Remix.sid",
    "MUSICIANS/A/Arturo_Dente/Mega-Run.sid",
)


def tune(source, hvsc=None) -> Path:
    """The ``.sid`` file ``source``: a local path, else a path under ``hvsc``, else an HVSC name
    resolved through ``$HVSC``, pysidtracker's tune cache or the mirror."""
    path = Path(source)
    if path.is_file():
        return path
    if hvsc is not None and (Path(hvsc) / source).is_file():
        return Path(hvsc) / source
    from pysidtracker.testing import resolve_tune  # pylint: disable=import-outside-toplevel

    found = resolve_tune(str(source))
    if found is None:
        raise FileNotFoundError(f"{source}: no such tune")
    return Path(found)


def multi_sid(raw: bytes) -> bool:
    """Whether the tune ``raw`` plays more than one SID: its header's 2nd SID address (PSID v3
    on) or 3rd (v4 on), or a GoatTracker 2 build with a channel past the first SID's three
    voices."""
    try:
        head = parse_sid_header(raw)
        if head.version >= 3 and head.second_sid or head.version >= 4 and head.third_sid:
            return True
        if find_format(raw).name != "goattracker2":
            return False
        voices = core_of_sid(raw).build.voices or ()
    except (SidError, SidFormatError):
        return False
    return len(voices) > 3 or any(off is not None and off >= 0x20 for off in voices)


def name(row: dict) -> str:
    """A song's output name: its tune's file stem, after its md5's first 8 digits when it has
    one, then ``-s<k>`` for a 0-based ``subtune`` k past the first."""
    stem = Path(row["path"]).stem
    k = int(row.get("subtune") or 0)
    return (f"{row['md5'][:8]}-{stem}" if row.get("md5") else stem) + f"-s{k}" * bool(k)


def songs(tunes, subtune: int | str = 0, min_seconds: float = 0) -> list:
    """Tune rows' songs, each its row with its 0-based ``subtune`` (``"all"``: each of the
    tune's ``songs``), but those its ``lengths`` (seconds per song) put under ``min_seconds``."""
    out = []
    for row in tunes:
        lengths = (row.get("lengths") or "").split()
        ks = range(int(row.get("songs") or 1)) if subtune == "all" else [int(subtune)]
        out += [
            row | {"subtune": k}
            for k in ks
            if k >= len(lengths) or float(lengths[k]) >= min_seconds
        ]
    return out


def rows(sources, player: str = "", subtunes: int | None = None) -> list:
    """Tune rows (``path`` and any other columns) of tune paths and of ``.csv`` tune lists (a
    survey ``find`` list or an earlier result table) and of directories' ``.sid`` files (with
    their md5), the lists' rows filtered by their SIDId ``player`` (a regex) and ``songs``."""
    out = []
    for source in sources:
        if Path(source).is_dir():
            out += [
                {"path": str(p), "md5": hashlib.md5(p.read_bytes()).hexdigest()}
                for p in sorted(Path(source).rglob("*.sid"))
            ]
            continue
        if not str(source).endswith(".csv"):
            out.append({"path": str(source)})
            continue
        with open(source, newline="", encoding="utf-8") as fh:
            out += [
                r
                for r in csv.DictReader(fh)
                if re.search(player, r.get("player", ""), re.I)
                and (subtunes is None or int(r.get("songs") or 1) <= subtunes)
            ]
    return out


def corpus_parser(doc: str):
    """An argument parser described by ``doc``'s first line, taking tune ``sources`` (tunes,
    directories or .csv tune lists), ``--hvsc`` and a ``--player`` regex."""
    ap = argparse.ArgumentParser(description=doc.split("\n", 1)[0])
    ap.add_argument("sources", nargs="+", help="tunes, directories or .csv tune lists")
    ap.add_argument("--hvsc", type=Path, help="HVSC root the lists' paths are under")
    ap.add_argument("--player", default="", help="regex of the lists' players to keep")
    return ap


def run_corpus(fn, tunes: list, tasks: list, jobs: int, out: Path | None = None) -> list:
    """Each of ``tunes``' record: ``fn`` of its task run in parallel over ``jobs`` processes with
    progress, headed by the row's path and player (``error`` where it raised), written to ``out``
    as JSON if given."""
    recs = []
    for i, rec, err in tqdm(imap(fn, tasks, jobs), total=len(tasks), unit="tune"):
        head = {"path": tunes[i]["path"], "player": tunes[i].get("player", "")}
        recs.append(head | (rec if rec is not None else {"error": repr(err)}))
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(recs, indent=1), encoding="utf-8")
    return recs
