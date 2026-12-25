# -*- coding: utf-8 -*-
"""parity: the probes, the reference round trip, and the four buckets of a difference."""
import copy
import json

import pytest

from samebytes import parity


@pytest.fixture(scope="module")
def now():
    """One collection for the module: the spawn probe starts a pool."""
    return parity.collect()


def test_collect_has_every_probe(now):
    """The probe set a reference file is keyed by."""
    assert set(now) == {"libm", "numpy", "csv", "parse", "pandas", "spawn", "host"}
    assert now["csv"]["crlf"] is True and now["csv"]["float_round_trip"] is True
    assert now["spawn"]["ok"] is True, now["spawn"]


def test_probe_grids_are_pinned(monkeypatch):
    """The argument grids the probes CALL are exactly what references were recorded with.

    The calls are recorded from the probes themselves, so a grid edited inside
    a probe is caught, not only one edited in this table.  `_grid` is
    additions and multiplications only, correctly rounded on every IEEE host,
    so the hashes are host-independent.  If one moves, every recorded
    reference stops being comparable: that is a new probe set, not an edit.
    """
    calls, real = [], parity._grid
    monkeypatch.setattr(parity, "_grid", lambda *a: calls.append(a) or real(*a))
    parity.probe_libm()
    parity.probe_numpy()
    parity.probe_parse()
    monkeypatch.setattr(parity, "_grid", real)
    grids = {
        (0.05, 8.0, 512): "438c72aef619a2ef",
        (1.0000001, 5000.0, 512): "7825f72b9111067f",
        (0.0, 180.0, 512): "e659aa3e7f08ed32",
        (1e-6, 1e9, 512): "93865787b63a7d99",
        (0.1, 1e6, 512): "d0af3677bc4a88ea",
        (-2.0, 35.0, 512): "6a89a5088c755f43",
        (100.0, 20000.0, 512): "7f3e28d1c86c71de",
        (0.001, 1.0, 512): "0433b8c9aca076ca",
        (1.0, 50000.0, 512): "e4748558bb4b2ba8",
    }
    assert sorted(set(calls)) == sorted(grids)
    got = {k: parity._hash_floats(parity._grid(*k)) for k in grids}
    assert got == grids


def test_record_then_check_matches(tmp_path, capsys, now):
    """A reference recorded here compares clean here."""
    ref = tmp_path / "ref.json"
    assert parity.main(["--record", "--reference", str(ref)]) == 0
    assert parity.main(["--reference", str(ref)]) == 0
    assert "ALL PROBES MATCH" in capsys.readouterr().out


def test_missing_reference_exits_2_with_the_hint(tmp_path, capsys):
    """No file: exit 2, and the wrapper's own instruction is the one printed."""
    rc = parity.main(["--reference", str(tmp_path / "none.json")],
                     hints={"record_missing": "python platform_check.py --record"})
    assert rc == 2
    assert "Run:  python platform_check.py --record" in capsys.readouterr().out


def _with(now, key, value):
    """A copy of `now` with one dotted key changed, as a reference."""
    ref = copy.deepcopy(now)
    a, b = key.split(".")
    ref[a][b] = value
    return ref


def _report(now, ref, capsys, hints=None):
    """report()'s exit code and printed text."""
    rc = parity.report(now, ref, hints)
    return rc, capsys.readouterr().out


def test_a_pandas_version_is_never_called_a_defect(now, capsys):
    """str_dtype differing (pandas 2 vs 3) lands in the pandas bucket, not under BROKEN."""
    rc, out = _report(now, _with(now, "pandas.str_dtype", "elsewhere"), capsys)
    assert rc == 1 and "PANDAS DTYPE CONTRACT DIFFERS" in out and "BROKEN" not in out


def test_libm_divergence_is_a_host_property(now, capsys):
    """A libm hash differing is reported as divergence with re-baseline advice, not a defect."""
    rc, out = _report(now, _with(now, "libm.exp", "0" * 16), capsys,
                      {"rebaseline": "py verify.py baseline"})
    assert rc == 1 and "LIBM / NUMPY DIVERGENCE" in out and "BROKEN" not in out
    assert "Re-baseline on this host (py verify.py baseline)" in out


def test_csv_or_spawn_difference_is_broken(now, capsys):
    """The two things a project controls: a difference there is a defect."""
    rc, out = _report(now, _with(now, "csv.crlf", False), capsys)
    assert rc == 1 and "BROKEN" in out


# `probe_parse` before pandas 3.1 and from it: Windows and Linux, x86-64 and
# arm64 alike.  An arm64 Mac's build of the old reader rounds a third way.
OLD_READER, ROUNDED = "bac3a8fa46a92f50", "e66e8154b461d237"
OLD_READER_ON_AN_ARM_MAC = "a4fc970df2f7085a"


def test_the_default_reader_is_one_of_those_recorded(now):
    """What each generation of pandas makes of the text, so another is noticed."""
    import platform

    import pandas as pd
    want = ROUNDED
    if tuple(map(int, pd.__version__.split(".")[:2])) < (3, 1):
        arm_mac = (platform.system(), platform.machine()) == ("Darwin", "arm64")
        want = OLD_READER_ON_AN_ARM_MAC if arm_mac else OLD_READER
    assert now["parse"]["default"] == want


@pytest.mark.filterwarnings("ignore:The 'float_precision'")
def test_the_probe_tells_a_correctly_rounded_reader(monkeypatch):
    """pandas 3.1's reader, on any pandas, gives the correctly rounded hash."""
    import functools

    import pandas as pd
    monkeypatch.setattr(pd, "read_csv", functools.partial(
        pd.read_csv, float_precision="round_trip"))
    assert parity.probe_parse()["default"] == ROUNDED
    text = parity._grid(0.001, 1.0, 512) + parity._grid(1.0, 50000.0, 512)
    assert parity._hash_floats(text) == ROUNDED != OLD_READER


def test_another_decimal_reader_moves_floats_and_says_the_remedy(now, capsys):
    """Its own bucket: not a defect, not the dtype one that says no float moves."""
    ref = _with(_with(now, "parse.default", "0" * 16), "host.pandas", "9.9.9")
    rc, out = _report(now, ref, capsys)
    assert rc == 1 and "READS DECIMALS DIFFERENTLY" in out
    assert "recorded with (9.9.9)" in out and "tolerance" not in out
    assert "BROKEN" not in out and "moves no float" not in out


def test_the_same_pandas_reading_otherwise_is_the_hosts(now, capsys):
    """An arm64 Mac: installing the pandas it already has is no remedy."""
    rc, out = _report(now, _with(now, "parse.default", "0" * 16), capsys)
    assert rc == 1 and "READS DECIMALS DIFFERENTLY" in out
    assert "install the pandas" not in out and "with a tolerance" in out


def test_a_probe_the_reference_lacks_is_never_a_match(now, capsys):
    """A reference from before a probe: named, with how to re-record, and exit 1."""
    ref = copy.deepcopy(now)
    del ref["parse"]
    rc, out = _report(now, ref, capsys, {"record": "py platform_check.py --record"})
    assert rc == 1 and "ALL PROBES MATCH" not in out and "BROKEN" not in out
    assert "OLDER THAN THESE PROBES" in out and "not in the reference" in out
    assert "(py platform_check.py --record)" in out


def test_host_facts_are_never_compared(now, capsys):
    """Another CPU count or pandas version alone is informational."""
    ref = _with(_with(now, "host.cpu_count", 1), "host.pandas", "0.0")
    rc, out = _report(now, ref, capsys, {"hashes_doc": "versions.md"})
    assert rc == 0 and "(reference: 1)" in out and "committed in versions.md" in out


def test_reference_file_is_lf_json(tmp_path, now):
    """--record writes sorted JSON with LF endings, whatever the platform."""
    ref = tmp_path / "ref.json"
    parity.main(["--record", "--reference", str(ref)])
    raw = ref.read_bytes()
    assert b"\r\n" not in raw and json.loads(raw)["csv"]["crlf"] is True


LOCK = (
    "# a comment\n"
    "numpy==2.5.2\n"
    "Python_Dateutil==2.9.0.post0   # inline comment\n"
    "pandas[performance]==3.0.5\t# tab comment\n"
    'pywin32==311; sys_platform == "win32"\n'
    "requests>=2\n"
    "-r other.txt\n"
    "samebytes @ git+https://github.com/loggger101/samebytes@v0.1.0\n"
)


def _lock(tmp_path, text):
    """Write a lock file and return its path."""
    p = tmp_path / "lock.txt"
    p.write_text(text)
    return str(p)


def test_read_lock_pins_and_unreadable(tmp_path):
    """Exact pins are read (extras, comments, odd case); every other line is kept, verbatim."""
    pins, unreadable = parity.read_lock(_lock(tmp_path, LOCK))
    assert pins == [("numpy", "2.5.2"), ("Python_Dateutil", "2.9.0.post0"),
                    ("pandas", "3.0.5")]
    assert unreadable == ['pywin32==311; sys_platform == "win32"', "requests>=2",
                          "-r other.txt",
                          "samebytes @ git+https://github.com/loggger101/samebytes@v0.1.0"]


def test_lock_all_match_is_0_and_names_normalise(tmp_path, capsys):
    """python-dateutil installed matches a pin spelled Python_Dateutil."""
    path = _lock(tmp_path, "numpy==2.5.2\nPython_Dateutil==2.9.0.post0\n")
    rc = parity.lock_report(path, {"numpy": "2.5.2", "python-dateutil": "2.9.0.post0"})
    assert rc == 0 and "2 of 2 pins match" in capsys.readouterr().out


def test_lock_differ_and_missing_are_1(tmp_path, capsys):
    """Another version is DIFFER, an absent package MISSING; both fail."""
    path = _lock(tmp_path, "numpy==2.5.2\npandas==3.0.5\n")
    rc = parity.lock_report(path, {"numpy": "2.2.6"})
    out = capsys.readouterr().out
    assert rc == 1 and "DIFFER" in out and "MISSING" in out and "2 of 2 pins differ" in out


def test_lock_unreadable_line_is_never_a_pass(tmp_path, capsys):
    """A line that cannot be checked fails the lock even when every pin matches."""
    path = _lock(tmp_path, "numpy==2.5.2\nrequests>=2\n")
    rc = parity.lock_report(path, {"numpy": "2.5.2", "requests": "2.34.2"})
    out = capsys.readouterr().out
    assert rc == 1 and "NOT CHECKED" in out and "could not be checked" in out


def test_lock_reads_this_interpreter(tmp_path):
    """Without an injected table, the installed versions are this interpreter's."""
    path = _lock(tmp_path, "pytest==%s\n" % pytest.__version__)
    assert parity.lock_report(path) == 0


def test_lock_with_record_is_refused(tmp_path):
    """--lock checks a host, so recording with it is an argument error."""
    with pytest.raises(SystemExit) as e:
        parity.main(["--record", "--lock", "x.txt", "--reference", str(tmp_path / "r.json")])
    assert e.value.code == 2


def test_lock_runs_even_without_a_reference(tmp_path, capsys):
    """A missing reference still exits 2, and the lock is still checked and printed."""
    path = _lock(tmp_path, "numpy==0.0.0\n")
    rc = parity.main(["--reference", str(tmp_path / "none.json"), "--lock", path])
    out = capsys.readouterr().out
    assert rc == 2 and "LOCK" in out and "DIFFER" in out


def test_probes_match_but_lock_differs_is_1(tmp_path, capsys, now):
    """All probes matching does not hide a pin that differs."""
    ref = tmp_path / "ref.json"
    parity.main(["--record", "--reference", str(ref)])
    path = _lock(tmp_path, "numpy==0.0.0\n")
    assert parity.main(["--reference", str(ref), "--lock", path]) == 1
    assert "ALL PROBES MATCH" in capsys.readouterr().out
