# -*- coding: utf-8 -*-
"""Is THIS host able to reproduce the committed numbers?  Answer in ~10 seconds.

Written for economicspace (as `platform_check.py`), an asteroid-mining
pipeline whose code is portable: every path goes through `os.path.join` and
its worker pool asks for `spawn` explicitly.

What does NOT travel is BIT-IDENTITY, and that project depends on it: every
release is argued from a cell hash, and a 20-cell campaign is
26 hours of work whose value is that it can be compared to one.  Three things
can break that comparison without anything being wrong with the model, and
all are silent:

  1. `pandas.to_csv` defaults `lineterminator` to `os.linesep`.  A catalog
     written on Linux is LF where every committed hash was taken over CRLF, so
     a byte-perfect run reports DIFFER on every cell.  This is FIXED at source
     (the terminator is pinned in every writer: calc, spacevalue's build,
     spacecost's `build`, and `verify.py`); the check here is the regression
     test for that fix.

  2. `math.exp`, `math.log` and `math.cos` are the platform libm, and
     `numpy` chooses SIMD kernels per architecture.  None of them is required
     by IEEE 754 to be correctly rounded, so glibc on aarch64 and the Windows
     UCRT on x86-64 may disagree in the last bit.  The rocket equation is
     `math.exp(dv / ve)` and the mass every ranking runs on comes out of
     `np.power(10.0, -H / 5.0)`, so a one-ULP difference there reaches the
     ranking.  This one CANNOT be fixed, only measured, which is what this
     file is for.

  3. `pandas.read_csv` with no `float_precision` read some decimals off in
     the last bits until pandas 3.1, which reads every one correctly rounded.
     A pipeline that loads its tables that way gets other inputs from the
     same file, so other results: 60 columns of an economicspace cell, by at
     most 5e-13.  The remedy is the pandas the numbers were measured with,
     except on an arm64 Mac, whose build of the old reader rounds a third way.

The probe ARGUMENT RANGES are that model's own (see each probe), and they are
kept exactly as recorded: a reference file is only comparable with the probe
set that wrote it.

Usage:

    python -m samebytes parity --record    # on the reference host, once
    python -m samebytes parity             # on the new host: compare and report
    python -m samebytes parity --lock requirements-lock.txt
                                           # ... and check the installed packages

`--record` writes the reference (`platform_reference.json` in the current
directory unless `--reference` names another), which the project commits.
The default mode recomputes every probe and diffs it against that file.  A
reference value typed into prose goes stale, so this one is computed on both
sides and never written down by hand.

A project that wraps this (economicspace's `platform_check.py` does) passes
its reference path and its own commands for the printed hints; see `HINTS`.

`--lock FILE` also compares every installed distribution named in a file of
exact pins (`name==version`) with its pin.  A probe that differs on a host
running other versions of numpy or pandas is the packages' difference until
the lock is installed; this says which.

Exit codes: 0 all probes (and pins) match, 1 a probe or pin differs, 2 the
reference is missing.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import sys

from .frames import float_hash


# The launcher to name in a printed instruction.  `py` is the Windows launcher
# and does not exist anywhere else, so a hint that says it is wrong advice on
# the host that most needs the hint.
_PY = "py" if os.name == "nt" else os.path.basename(sys.executable)

DEFAULT_REFERENCE = "platform_reference.json"

# The four project-specific phrases the report prints.  A wrapper passes its
# own (spacemission names `verify.py baseline` and CLAUDE.md); these defaults
# name this package's commands.
#   rebaseline      what re-takes a baseline on this host
#   record          what re-records the reference, in the pandas advice
#   record_missing  what to run when there is no reference file at all
#   traps_doc       where the project writes down its dtype traps
#   hashes_doc      where the project keeps the hashes a match makes comparable
HINTS = {
    "rebaseline": "re-take your baselines here",
    "record": "%s -m samebytes parity --record" % _PY,
    "record_missing": "python -m samebytes parity --record",
    "traps_doc": "your code",
    "hashes_doc": "your records",
}


# -----------------------------------------------------------------------------
# EXACT FLOAT HASHING
# -----------------------------------------------------------------------------
def _hash_floats(values) -> str:
    """sha256 of the raw IEEE 754 bit patterns, first 16 hex digits.

    `struct.pack` rather than `repr` because this has to be sensitive to the
    last bit and nothing else: repr would compare correctly today and hide a
    difference the moment anything reformatted it.  Sixteen digits to match the
    width spacemission's `verify.py` and every release note already quote.
    The one implementation is `frames.float_hash`.
    """
    return float_hash(values, 16)


def _grid(lo: float, hi: float, n: int):
    """`n` evenly spaced float64 values across [lo, hi], endpoints included.

    Written out rather than taken from numpy so the ARGUMENTS are identical on
    every host by construction.  If the grid itself came from `np.linspace`,
    a numpy difference would move the inputs as well as the outputs and the
    probe could not say which had happened.
    """
    if n == 1:
        return [lo]
    step = (hi - lo) / (n - 1)
    return [lo + step * i for i in range(n)]


# -----------------------------------------------------------------------------
# THE PROBES
# -----------------------------------------------------------------------------
def probe_libm() -> dict:
    """The stdlib transcendentals the mass cascade actually calls.

    Argument ranges are the model's own:

      exp   `math.exp(dv / ve)` in the rocket equation.  dv runs to ~20 km/s
            and effective exhaust velocity from ~3 km/s (chemical) to ~50 km/s
            (electric), so the ratio spans roughly 0.05 to 8.
      log   `isp * g0 * math.log(r_ret_eff)` inverting the same relation, so
            the argument is a mass ratio, 1.0 upward.
      cos   `math.cos(math.radians(i))` on orbital inclination in degrees.
      sqrt  IEEE 754 REQUIRES correct rounding for sqrt, so this one is a
            CONTROL: it must match on every conforming host, and a mismatch
            here means something far more basic is wrong than a libm variance.
      pow   the `**` operator, which routes to libm pow for non-integer powers.
    """
    return {
        "exp":  _hash_floats(math.exp(x) for x in _grid(0.05, 8.0, 512)),
        "log":  _hash_floats(math.log(x) for x in _grid(1.0000001, 5000.0, 512)),
        "cos":  _hash_floats(math.cos(math.radians(x)) for x in _grid(0.0, 180.0, 512)),
        "sqrt": _hash_floats(math.sqrt(x) for x in _grid(1e-6, 1e9, 512)),
        "pow":  _hash_floats(x ** 0.3333333333333333 for x in _grid(0.1, 1e6, 512)),
    }


def probe_numpy() -> dict:
    """The vectorised calls, where numpy picks a kernel per architecture.

    `np.power(10.0, -H / 5.0)` is the one that matters most: it is the H to
    diameter conversion in `catalog.py`, so it sets `estimated_mass_kg`, and
    mass is what the ranking runs on.  A one ULP move there is the same class
    of thing as the pyarrow CSV engine that was measured at 4.8x and REJECTED
    for moving that column by 1e-13 relative.

    The inputs are built from a Python list so the grid is bit-identical across
    hosts before numpy ever sees it; see `_grid`.
    """
    import numpy as np
    h = np.asarray(_grid(-2.0, 35.0, 512), dtype=np.float64)
    dv = np.asarray(_grid(100.0, 20000.0, 512), dtype=np.float64)
    return {
        "np_power_h":  _hash_floats(np.power(10.0, -h / 5.0).tolist()),
        "np_exp":      _hash_floats(np.exp(dv / (3000.0 * 9.80665)).tolist()),
        "np_log":      _hash_floats(np.log(1.0 + dv / 1000.0).tolist()),
        "np_sqrt":     _hash_floats(np.sqrt(dv).tolist()),
        "np_sum":      _hash_floats([float(np.sum(np.sin(dv)))]),
    }


def probe_csv() -> dict:
    """The CSV contract: line terminator, float repr, and the round trip.

    `lineterminator` is checked against CRLF explicitly rather than against
    `os.linesep`, because the point is that it must NOT follow the platform.

    The round trip is `float_precision="round_trip"`, which spacemission's
    `verify.py` depends on absolutely: the default C parser is fast and NOT
    correctly rounded, and reading a baseline without it reports 64 of 139
    columns as differing while every file hashes identical.
    """
    import pandas as pd
    df = pd.DataFrame({
        "f": [1.0 / 3.0, 119898.18458829961, 2.2250738585072014e-308],
        "s": ["a", "", None],
    })
    written = df.to_csv(index=False, lineterminator="\r\n")

    import io as _io
    back = pd.read_csv(_io.StringIO(written), float_precision="round_trip")
    round_trips = all(
        float(a) == float(b)
        for a, b in zip(df["f"].tolist(), back["f"].tolist())
    )
    return {
        "crlf": "\r\n" in written and "\n\n" not in written,
        "float_round_trip": round_trips,
        "repr_hash": _hash_floats(df["f"].tolist()),
    }


def probe_parse() -> dict:
    """What `pandas.read_csv` makes of a decimal when nobody says how.

    `probe_csv` reads with the round-trip parser, on which every version
    agrees, so it passed a pandas 3.1 host whose every default read had
    changed (economicspace, 2026-12-25).  A pipeline's own loader takes the
    default: it is deterministic within a version, and `read_exact` would move
    its numbers.

    The text is `repr` of two pinned grids, up to 17 digits a value, over the
    size of a fraction and of a price.  On pandas before 3.1 a quarter of them
    (268 of 1,024) come back off, mostly by one unit in the last place and at
    worst by 202, on a small value: 3e-14 of it.  Windows and Linux agree on
    all of them, x86-64 and arm64 alike; an arm64 Mac does not (measured on
    pandas 3.0.5, 2026-12-25).
    """
    import io as _io

    import pandas as pd
    text = [repr(x) for x in _grid(0.001, 1.0, 512) + _grid(1.0, 50000.0, 512)]
    back = pd.read_csv(_io.StringIO("x\n" + "\n".join(text) + "\n"))["x"]
    return {"default": _hash_floats(back.tolist())}


def probe_pandas_dtypes() -> dict:
    """The dtype contract, which is the half `probe_csv` cannot see.

    `probe_csv` checks the FLOAT path: line terminator, repr, round trip.
    Every trap this project has actually been bitten by lives on the OBJECT
    path instead, and all three share one premise, that the dtype is inferred
    from the data rather than declared:

      empty_is_nan      an all-empty object column writes as bare commas and
                        reads back as float64-of-NaN, so a live `""` meets a
                        `nan`.  Trap 3 of the three that produced one identical
                        symptom while the files hashed MATCH.
      bool_with_gap     a bool column with one missing value.  `.astype(bool)`
                        reads NaN and the string "False" as True, which is why
                        `_truthy(series, default=...)` exists.
      str_dtype         what pandas infers for a plain text column.  pandas
                        2.x gives `object`; 3.0 gives an Arrow-backed `str`,
                        and that change is why this probe was added.

    None of these is a float, so none of them moves a cell hash on its own.
    They move BEHAVIOUR, and a host where they differ will produce a correct
    looking run that is wrong somewhere nothing hashes.
    """
    import io as _io

    import pandas as pd

    df = pd.DataFrame({
        "empty": ["", "", ""],
        "flag":  [True, False, None],
        "text":  ["a", "bb", "ccc"],
    })
    written = df.to_csv(index=False, lineterminator="\r\n")
    back = pd.read_csv(_io.StringIO(written))

    return {
        # True means the empty column came back as all-null, whatever its dtype.
        "empty_is_nan": bool(back["empty"].isna().all()),
        # The dtype a missing value forces a bool column into.
        "bool_with_gap": str(back["flag"].dtype),
        # object (pandas 2.x) or str (pandas 3.0 Arrow-backed strings).
        "str_dtype": str(back["text"].dtype),
    }


def probe_spawn() -> dict:
    """A `spawn` pool must start and a worker must see what the parent sees.

    This is the cheap version of spacemission's `verify.py` check 3.  It does
    not touch the pipeline; it only proves the platform can do the thing the
    pipeline asks for, because `mp.get_context("spawn")` on Linux is a supported
    but not DEFAULT context, and a container with no writable /dev/shm fails it.
    """
    import multiprocessing as mp
    try:
        with mp.get_context("spawn").Pool(processes=2) as pool:
            got = pool.map(_worker_probe, [1.0, 2.0, 3.0])
        return {"ok": True, "hash": _hash_floats(got)}
    except Exception as exc:                       # noqa: BLE001
        return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}


def _worker_probe(x: float) -> float:
    """One unit of spawn-pool work, at module scope so it can be pickled.

    A lambda or a closure would fail to pickle under `spawn`, which is exactly
    the failure this probe is meant to rule out, so it must be a plain
    top-level function.
    """
    return math.exp(x) + math.log(x + 1.0)


# -----------------------------------------------------------------------------
# HOST FACTS
# -----------------------------------------------------------------------------
def host_facts() -> dict:
    """What this host is, for the report only; never compared.

    Deliberately outside the probe set: an aarch64 Linux box is SUPPOSED to
    differ here, and failing on it would make the check useless for the job it
    exists to do.
    """
    try:
        import numpy as np
        numpy_v = np.__version__
    except Exception:                              # noqa: BLE001
        numpy_v = "missing"
    try:
        import pandas as pd
        pandas_v = pd.__version__
    except Exception:                              # noqa: BLE001
        pandas_v = "missing"
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "machine": platform.machine(),
        "system": platform.system(),
        "libc": "/".join(x for x in platform.libc_ver() if x) or "n/a",
        "numpy": numpy_v,
        "pandas": pandas_v,
        "cpu_count": os.cpu_count(),
        "float_repr_style": sys.float_info.dig,
    }


def collect() -> dict:
    """Every probe plus the host facts, as one JSON-serialisable dict."""
    return {
        "libm": probe_libm(),
        "numpy": probe_numpy(),
        "csv": probe_csv(),
        "parse": probe_parse(),
        "pandas": probe_pandas_dtypes(),
        "spawn": probe_spawn(),
        "host": host_facts(),
    }


# -----------------------------------------------------------------------------
# REPORTING
# -----------------------------------------------------------------------------
def _flatten(d: dict, prefix: str = "") -> dict:
    """`{"libm": {"exp": x}}` becomes `{"libm.exp": x}`, for a flat diff."""
    out = {}
    for k, v in d.items():
        key = prefix + k
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def report(now: dict, ref: dict, hints: dict = None) -> int:
    """Print the comparison and return the process exit code.

    `hints` overrides any of `HINTS`, the project-specific phrases printed in
    the advice.

    Groups the result SIX ways, because the six have different remedies:

      csv.* / spawn.*   a BUG to fix.  These are the two things a project
                        controls: the line terminator pinned in every CSV
                        writer, and a worker pool that asks for `spawn`
                        explicitly.  A difference here means one of those was
                        undone.
      libm.* / numpy.*  a property of the host's math library that no edit
                        will change.  Cell hashes stop being comparable
                        ACROSS hosts; within one host they stay exact.
      parse.*           how the installed pandas reads a decimal.  It MOVES
                        FLOATS, so hashes stop being comparable, and unlike
                        libm it usually has a remedy: install the pandas the
                        reference was recorded with.  When that is the one
                        installed, its build for this machine differs and
                        there is none.
      pandas.*          a property of the installed pandas, which no edit
                        here will change either -- but unlike libm it moves
                        no float, so a run can hash MATCH and still behave
                        differently.  See `probe_pandas_dtypes`.
      host.*            expected and informational.
      not in the reference   a probe newer than the file.  Nothing says this
                        host matches on it, so it is never a match: re-record
                        on the reference host.

    The pandas bucket was split out of the defect bucket on 2026-09-08:
    `str_dtype` is `object` on pandas 2.x and `str` on 3.0, so a host on the
    other major version was being reported under a banner reading "BROKEN:
    these are defects", which is the one thing it is not.  A checker that cries
    defect at a library version is the "a broken checker looks exactly like a
    broken release" shape economicspace's LESSONS.md catalogues, and this one
    fired on the reference host itself.
    """
    h = dict(HINTS, **(hints or {}))
    flat_now, flat_ref = _flatten(now), _flatten(ref)
    hard, soft, lib, parse, new = [], [], [], [], []

    for key in sorted(flat_now):
        if key.startswith("host."):
            continue
        a, b = flat_now[key], flat_ref.get(key, "<absent>")
        if a == b:
            continue
        if key not in flat_ref:
            new.append((key, b, a))
        elif key.startswith(("libm.", "numpy.")):
            soft.append((key, b, a))
        elif key.startswith("parse."):
            parse.append((key, b, a))
        elif key.startswith("pandas."):
            lib.append((key, b, a))
        else:
            hard.append((key, b, a))

    print("\n  HOST")
    for k in ("python", "implementation", "machine", "system", "libc",
              "numpy", "pandas", "cpu_count"):
        mine = now["host"].get(k)
        theirs = ref["host"].get(k)
        flag = "" if mine == theirs else "   (reference: %s)" % theirs
        print("    %-16s %s%s" % (k, mine, flag))

    print("\n  PROBES")
    for key in sorted(flat_now):
        if key.startswith("host."):
            continue
        a = flat_now[key]
        said = ("not in the reference" if key not in flat_ref
                else "match" if a == flat_ref[key] else "DIFFER")
        print("    %-24s %-18s %s" % (key, a, said))

    if hard:
        print("\n  *** BROKEN: these are defects, not host properties ***")
        for key, want, got in hard:
            print("    %-24s reference %-14s got %s" % (key, want, got))

    if soft:
        print("\n  *** LIBM / NUMPY DIVERGENCE ***")
        for key, want, got in soft:
            print("    %-24s reference %-18s got %s" % (key, want, got))
        print("\n    This host's math library rounds at least one function")
        print("    differently from the reference host.  Nothing is wrong with")
        print("    the model and nothing can be edited to fix it.  What it")
        print("    means is that a cell hash produced here will not equal a")
        print("    cell hash produced there, so the two hosts' runs must be")
        print("    compared on VALUES with a tolerance, not on hashes.")
        print("    Re-baseline on this host (%s) and every" % h["rebaseline"])
        print("    comparison WITHIN this host stays exact.")

    if parse:
        print("\n  *** PANDAS READS DECIMALS DIFFERENTLY ***")
        for key, want, got in parse:
            print("    %-24s reference %-18s got %s" % (key, want, got))
        print("\n    `read_csv` turns the same text into other floats here than on")
        print("    the reference host.  Code that loads its tables that way starts")
        print("    from other inputs, so its results move in the last digits and")
        print("    no recorded hash is reproduced.  Nothing is wrong with the code")
        print("    or the data.")
        theirs = ref["host"].get("pandas")
        if now["host"].get("pandas") != theirs:
            print("    pandas 3.1 changed its default reader: install the pandas")
            print("    the reference was recorded with (%s)." % theirs)
        else:
            print("    This is the pandas the reference was recorded with, so its")
            print("    build for this machine rounds differently and nothing here")
            print("    can be installed to change it.  Compare the two hosts' runs")
            print("    on VALUES with a tolerance, not on hashes.")

    if new:
        print("\n  *** THE REFERENCE IS OLDER THAN THESE PROBES ***")
        for key, _want, got in new:
            print("    %-24s here %s" % (key, got))
        print("\n    The reference file holds no answer for them, so nothing")
        print("    says whether this host matches there.  Re-record it on the")
        print("    reference host (%s)." % h["record"])

    if lib:
        print("\n  *** PANDAS DTYPE CONTRACT DIFFERS ***")
        for key, want, got in lib:
            print("    %-24s reference %-18s got %s" % (key, want, got))
        print("\n    This is the installed pandas behaving differently from")
        print("    the reference host's, and it is NOT a defect: str_dtype")
        print("    reads `object` on pandas 2.x and `str` on 3.0.  Nothing")
        print("    here can be edited to change it, and it moves no float, so")
        print("    a cell hash may still MATCH.  What it moves is BEHAVIOUR,")
        print("    on the object path where every dtype trap in %s" % h["traps_doc"])
        print("    lives, so a run can look correct and be wrong in a place")
        print("    nothing hashes.  Re-read the .astype(bool) and empty-string")
        print("    rules before trusting a run from this host.")
        print("    If this fired on the host the reference NAMES, the")
        print("    reference is the thing that is wrong: it was recorded")
        print("    across two hosts.  Re-record it on one")
        print("    (%s)." % h["record"])

    if not (hard or soft or lib or parse or new):
        print("\n  ALL PROBES MATCH.  Cell hashes computed on this host are")
        print("  directly comparable with the ones committed in %s." % h["hashes_doc"])
        return 0
    return 1


# -----------------------------------------------------------------------------
# THE LOCK FILE
# -----------------------------------------------------------------------------
_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?==([^=\s;]+)$")


def _normalise(name: str) -> str:
    """A distribution name as PEP 503 compares it: lower case, runs of -_. as -."""
    return re.sub(r"[-_.]+", "-", name).lower()


def read_lock(path: str):
    """(pins, unreadable) from a requirements file of exact pins.

    `pins` is [(name, version)] for each `name==version` line (extras allowed,
    an inline ` #` comment stripped).  `unreadable` is every other non-comment
    line verbatim: a range, a URL, an `-r` include, or an environment marker,
    which cannot be evaluated without a dependency this package does not take.
    Those are reported as not checked, never skipped quietly.
    """
    pins, unreadable = [], []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = re.split(r"\s#", raw, maxsplit=1)[0].strip()
            if not line or line.startswith("#"):
                continue
            m = _PIN.match(line)
            if m:
                pins.append((m.group(1), m.group(3)))
            else:
                unreadable.append(line)
    return pins, unreadable


def installed_versions() -> dict:
    """{normalised name: version} for every distribution this interpreter sees.

    Where two copies of one distribution are on the path, the first found wins,
    as it does for an import.
    """
    from importlib import metadata
    out = {}
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if name:
            out.setdefault(_normalise(name), dist.version)
    return out


def lock_report(path: str, installed: dict = None) -> int:
    """Print each pin of the lock file at `path` against what is installed.

    0 when every pin matches and every line could be read; 1 otherwise.  The
    probes say whether this host's ARITHMETIC matches the reference; this says
    whether its PACKAGES are the ones the project pinned, which is the first
    thing to fix when a probe differs.  Versions are compared as the exact
    strings, the form `pip freeze` writes and a lock records.
    """
    pins, unreadable = read_lock(path)
    have = installed_versions() if installed is None else installed
    print("\n  LOCK  %s" % path)
    print("    %-24s %-16s %-16s" % ("package", "pinned", "installed"))
    bad = 0
    for name, want in pins:
        got = have.get(_normalise(name))
        verdict = "match" if got == want else ("MISSING" if got is None else "DIFFER")
        bad += verdict != "match"
        print("    %-24s %-16s %-16s %s" % (name, want, got or "(absent)", verdict))
    for line in unreadable:
        print("    %-58s NOT CHECKED" % line)
    if not bad and not unreadable:
        print("\n  %d of %d pins match the installed versions." % (len(pins), len(pins)))
        return 0
    print("\n  *** %d of %d pins differ from the installed versions%s." % (
        bad, len(pins),
        ", and %d line(s) could not be checked" % len(unreadable) if unreadable else ""))
    print("    Install the lock (pip install -r %s) before reading a probe" % path)
    print("    difference as the host's.")
    return 1


def main(argv=None, reference: str = None, hints: dict = None) -> int:
    """Record a reference, or check this host against one (and lock files).

    `reference` is the file a wrapper owns; given, it is the default for
    `--reference`.  `hints` is passed to `report` and supplies the missing-
    reference instruction.  Each `--lock FILE` is checked after the probes; the
    exit code is the probes' when they did not all match, else the locks'.
    """
    h = dict(HINTS, **(hints or {}))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--record", action="store_true",
                    help="write the reference file for this host")
    ap.add_argument("--reference", default=reference or DEFAULT_REFERENCE,
                    help="the reference file (default: %(default)s)")
    ap.add_argument("--lock", action="append", default=[], metavar="FILE",
                    help="also check the installed packages against this file "
                         "of exact pins (repeatable)")
    args = ap.parse_args(argv)
    if args.record and args.lock:
        ap.error("--lock checks a host; it cannot be combined with --record")
    ref_path = args.reference

    print("=" * 72)
    print("  PLATFORM PARITY PROBE")
    print("=" * 72)

    now = collect()

    if args.record:
        with open(ref_path, "w", encoding="utf-8", newline="") as f:
            json.dump(now, f, indent=2, sort_keys=True)
            f.write("\n")
        print("\n  Recorded -> %s" % ref_path)
        for k, v in sorted(_flatten(now).items()):
            print("    %-26s %s" % (k, v))
        return 0

    if not os.path.exists(ref_path):
        print("\n  No reference file at %s" % ref_path)
        print("  Run:  %s" % h["record_missing"])
        rc = 2
    else:
        with open(ref_path, encoding="utf-8") as f:
            ref = json.load(f)
        rc = report(now, ref, hints)
        print("")

    lock_rc = 0
    for path in args.lock:
        lock_rc |= lock_report(path)
    if args.lock:
        print("")
    return rc or lock_rc


if __name__ == "__main__":
    sys.exit(main())
