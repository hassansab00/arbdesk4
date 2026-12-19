"""Live rows leave only through the private archive, and only when switched on.

scripts/private_retirement.py counts every night and deletes only when the
repository variable AD4_PRIVATE_RETIREMENT is `on` and no job reads archived
history without the private mount. These tests pin both locks, the reader
scan behind the second, and the authenticated commit check the prune needs.
"""
import datetime as dt
import subprocess
import textwrap

import pytest

import archive_observations as ao
import private_retirement as pr


def _tree(tmp_path, files):
    for relative, text in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
    return tmp_path


READER_TREE = {
    "scripts/private_archive_read.py": "def verify_file(p): pass\n",
    # A generic reader: it joins data/archive with whatever dataset it is given.
    "scripts/history.py": """
        import os
        from private_archive_read import archive_root
        def read(name):
            return os.path.join(archive_root("."), "data", "archive", name)
    """,
    "scripts/uses_history.py": "import history\n",
    "scripts/launches.py": """
        import subprocess, sys
        subprocess.run([sys.executable, 'scripts/uses_history.py'])
    """,
    "scripts/only_mentions.py": '''
        """Not a reader: scripts/history.py is only named here."""
        # nor here: scripts/history.py
    ''',
    "scripts/private_writer.py": "import private_archive_read\n",
    "scripts/mirror_only.py": """
        from private_archive_read import verify_file
        verify_file("data/mirror/manifest.json")
    """,
    "scripts/unrelated.py": "import json\n",
}


def test_readers_are_found_through_imports_and_launched_scripts(tmp_path):
    reach = pr.archive_readers(_tree(tmp_path, READER_TREE))
    assert reach["history"] == {"history"}
    assert reach["uses_history"] == {"history"}
    assert reach["launches"] == {"history"}
    # A docstring or comment naming a script does not run it.
    assert reach["only_mentions"] == set()
    # The archive's own private_* writers are not readers, and neither is a
    # module that only verifies private files outside data/archive.
    assert reach["private_writer"] == set()
    assert reach["mirror_only"] == set()
    assert reach["unrelated"] == set()


def test_only_enabled_unmounted_reader_jobs_are_named(tmp_path):
    files = dict(READER_TREE)
    files[".github/workflows/w.yml"] = """
        on: workflow_dispatch
        env:
          SHARED: x
        jobs:
          bare:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/launches.py
          mounted_env:
            runs-on: ubuntu-latest
            env:
              AD4_PRIVATE_ARCHIVE_READ_ROOT: /tmp/r
            steps:
              - run: python scripts/uses_history.py
          mounted_by_prepare:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/private_capture_prepare.py
              - run: python scripts/history.py
          disabled:
            if: ${{ false }}
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/history.py
          not_a_reader:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/unrelated.py
    """
    assert pr.unmounted_readers(_tree(tmp_path, files)) == [("w.yml", "bare", ["history"])]


def test_the_real_repository_scan_runs():
    found = pr.unmounted_readers()
    assert all(isinstance(w, str) and isinstance(j, str) and readers for w, j, readers in found)


def test_retire_refuses_unless_switched_on(monkeypatch, tmp_path):
    monkeypatch.delenv(pr.SWITCH, raising=False)
    monkeypatch.setattr(pr, "unmounted_readers", lambda root=None, dataset=None: [])
    with pytest.raises(pr.RetirementRefused, match="not on"):
        pr.retire(tmp_path, "token", ["observations"])
    monkeypatch.setenv(pr.SWITCH, "yes")
    with pytest.raises(pr.RetirementRefused, match="not on"):
        pr.retire(tmp_path, "token", ["observations"])


def test_retire_refuses_while_a_reader_is_unmounted(monkeypatch, tmp_path):
    monkeypatch.setenv(pr.SWITCH, "on")
    monkeypatch.setattr(pr, "unmounted_readers",
                        lambda root=None, dataset=None: [("backtest.yml", "backtest", ["weather_history"])])
    with pytest.raises(pr.RetirementRefused, match="observations: unmounted readers: backtest.yml:backtest"):
        pr.retire(tmp_path, "token", ["observations"])
    monkeypatch.setattr(pr, "unmounted_readers",
                        lambda root=None, dataset=None: [("w.yml", "j", ["trade_reader"])])
    with pytest.raises(pr.RetirementRefused,
                       match="trades: the private mount cannot check out this dataset for its readers: w.yml:j"):
        pr.retire(tmp_path, "token", ["trades"])


def test_main_retire_without_the_switch_clones_and_deletes_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv(pr.SWITCH, raising=False)
    monkeypatch.setattr(pr, "unmounted_readers", lambda root=None, dataset=None: [])
    logged = []
    monkeypatch.setattr("common.log_run", lambda *a: logged.append(a))
    calls = []
    monkeypatch.setattr(pr.subprocess, "run", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(pr, "retire", lambda *a, **k: pytest.fail("retire must not run"))
    rc = pr.main(["retire", "--private-root", str(tmp_path / "new")])
    assert rc == 1 and calls == []
    assert logged[-1][0] == "private_retirement" and logged[-1][1] == "attention"
    assert '"ok": false' in capsys.readouterr().out


def test_plan_counts_by_dry_run_and_never_deletes(monkeypatch):
    seen = []

    def fake_rpc(fn, params=None):
        seen.append((fn, params))
        if fn == ao.TABLES["observations"]["prune_rpc"]:
            raise RuntimeError("HTTP 500")
        return {"ok": True, "would_delete": 7}

    monkeypatch.setattr(ao, "_rpc", fake_rpc)
    monkeypatch.setattr(ao, "effective_keep_days", lambda spec, override=None: (5, {}))
    now = dt.datetime(2026, 12, 11, 3, 0, tzinfo=dt.timezone.utc)
    report = pr.plan(now=now)
    assert set(report) == set(ao.TABLES)
    assert all(p["p_dry_run"] is True and p["p_expected_rows"] is None for _, p in seen)
    assert report["observations"]["ok"] is False
    assert report["observations"]["refused"] == "RuntimeError"
    others = [d for n, d in report.items() if n != "observations"]
    assert others and all(d["ok"] and d["would_delete"] == 7 for d in others)


def test_plan_carries_a_refusal_through(monkeypatch):
    monkeypatch.setattr(ao, "_rpc", lambda fn, params=None: {"ok": False, "error": "floor"})
    monkeypatch.setattr(ao, "effective_keep_days", lambda spec, override=None: (5, {}))
    report = pr.plan()
    assert all(d["ok"] is False and d["refused"] == "floor" for d in report.values())


@pytest.mark.parametrize("whole_days,is_date", [(False, False), (True, False), (True, True), (False, True)])
def test_cutoff_is_what_the_export_used(whole_days, is_date):
    now = dt.datetime(2026, 12, 11, 2, 37, 5, tzinfo=dt.timezone.utc)
    spec = {"whole_utc_days": whole_days, "cutoff_is_date": is_date}
    stamp = now - dt.timedelta(days=4)
    if whole_days:
        stamp = stamp.replace(hour=0, minute=0, second=0, microsecond=0)
    expected = stamp.date() if is_date else stamp
    assert ao.cutoff_for(spec, 4, now) == expected


def test_private_commit_check_fetches_with_the_archive_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("AD4_PRIVATE_ARCHIVE_ROOT", str(tmp_path))
    monkeypatch.setenv("AD4_PRIVATE_ARCHIVE_TOKEN", "t0ken")
    monkeypatch.setenv("AD4_PRIVATE_ARCHIVE_BRANCH", "trunk")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    calls = []

    def fake_run(cmd, **kw):
        calls.append((cmd, kw.get("env")))
        return subprocess.CompletedProcess(cmd, 0, "abc\n", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ok, why = ao.is_committed("data/archive/x/f.csv.gz", root=str(tmp_path))
    assert ok and why == "on origin/trunk"
    fetch, env = calls[0]
    assert fetch[:4] == ["git", "fetch", "--quiet", "origin"] and fetch[4] == "trunk"
    assert env is not None and env["GIT_CONFIG_KEY_1"].endswith(".extraheader")
    assert "t0ken" not in " ".join(fetch)


def test_public_commit_check_is_unchanged(monkeypatch, tmp_path):
    monkeypatch.delenv("AD4_PRIVATE_ARCHIVE_ROOT", raising=False)
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    calls = []

    def fake_run(cmd, **kw):
        calls.append((cmd, kw.get("env")))
        return subprocess.CompletedProcess(cmd, 0, "abc\n", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert ao.is_committed("data/archive/x/f.csv.gz", root=str(tmp_path)) == (True, "on origin/main")
    assert calls[0][0][4] == "main" and calls[0][1] is None


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          text=True, check=True).stdout.strip()


def test_changed_lists_new_and_modified_archive_files_only(tmp_path):
    root = tmp_path
    _git(root, "init", "-q")
    _tree(root, {"web/public/archive/index.json": "{}\n", "data/archive/a/old.csv.gz": "x",
                 "notes.txt": "n"})
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
    _tree(root, {"web/public/archive/index.json": "{\"a\": 1}\n",
                 "data/archive/a/new.csv.gz": "y", "notes.txt": "changed"})
    assert pr._changed(root, _git) == ["data/archive/a/new.csv.gz", "web/public/archive/index.json"]
    (root / "data/archive/a/old.csv.gz").unlink()
    with pytest.raises(pr.RetirementRefused, match="removed or renamed"):
        pr._changed(root, _git)


def test_the_pending_record_is_never_published(tmp_path):
    root = tmp_path
    _git(root, "init", "-q")
    _tree(root, {"web/public/archive/index.json": "{}\n"})
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
    _tree(root, {ao.PENDING: "{}", "data/archive/a/new.csv.gz": "y"})
    assert pr._changed(root, _git) == ["data/archive/a/new.csv.gz"]


@pytest.fixture
def staged_retire(monkeypatch, tmp_path):
    """retire() with git, the database and the network replaced by a log."""
    import private_archive_incremental as incremental
    import private_archive_snapshot as private

    monkeypatch.setenv(pr.SWITCH, "on")
    monkeypatch.setattr(pr, "unmounted_readers", lambda root=None, dataset=None: [])
    events = []
    pending = {}
    monkeypatch.setattr(private, "validate_destination", lambda *a, **k: {"branch": "main"})
    monkeypatch.setattr(private, "git", lambda root, *a, env=None: "c0ffee")
    monkeypatch.setattr(incremental, "checked_inventory", lambda root: {"files": {}})
    monkeypatch.setattr(ao, "save_pending", lambda p: (pending.clear(), pending.update(p)))
    monkeypatch.setattr(ao, "load_pending", lambda: dict(pending))

    def export_one(spec, name, args):
        events.append(("export", name))
        if name == "observations":
            return 1
        pending[name] = {"file": f"data/archive/{name}/f.csv.gz"}
        return 0

    monkeypatch.setattr(ao, "export_one", export_one)
    monkeypatch.setattr(pr, "_changed", lambda root, git: ["data/archive/x.csv.gz"])
    monkeypatch.setattr(pr, "_publish", lambda *a: events.append(("publish",)) or "beef")
    monkeypatch.setattr(ao, "prune_one", lambda spec, name, args: events.append(("prune", name)) or 0)
    import private_archive_read as reader
    monkeypatch.setattr(reader, "verify_file",
                        lambda path, root=None, commit=None: events.append(("verify", commit)))
    # retire() sets these for the exporter it calls; registering them first
    # makes the fixture's teardown take them back out of os.environ.
    for key in ("AD4_PRIVATE_ARCHIVE_ROOT", "AD4_PRIVATE_ARCHIVE_BRANCH"):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    return events, pending, tmp_path


def test_retire_publishes_before_any_prune_and_skips_failed_exports(staged_retire, monkeypatch):
    events, pending, root = staged_retire
    monkeypatch.setattr(pr, "unmounted_readers", lambda root=None, dataset=None:
                        [("w.yml", "j", ["trade_reader"])] if dataset == "trades" else [])
    pending["observations"] = {"file": "stale-from-november"}
    report = pr.retire(root, "token", ["books", "forecasts", "observations", "trades"])
    assert events == [("export", "books"), ("export", "forecasts"), ("export", "observations"),
                      ("publish",), ("verify", "beef"), ("prune", "books"),
                      ("verify", "beef"), ("prune", "forecasts")]
    assert report["remote_commit"] == "beef" and report["ok"] is False
    assert report["datasets"]["observations"] == {"export_rc": 1}
    # A job reads trades and the mount cannot check it out: neither exported nor pruned.
    assert report["datasets"]["trades"]["refused"].startswith("the private mount cannot")


def test_a_requeued_export_is_verified_and_pruned_with_nothing_new_to_publish(
        staged_retire, monkeypatch):
    """A run that pushed its file but never pruned is finished by the next run."""
    events, pending, root = staged_retire
    monkeypatch.setattr(pr, "_changed", lambda root, git: [])
    report = pr.retire(root, "token", ["books"])
    assert events == [("export", "books"), ("verify", "c0ffee"), ("prune", "books")]
    assert report["remote_commit"] == "c0ffee" and report["ok"] is True


def test_a_queued_file_that_fails_verification_is_not_pruned(staged_retire, monkeypatch):
    events, _, root = staged_retire
    import private_archive_read as reader

    def refuse(path, root=None, commit=None):
        raise ValueError("not in the receipt")

    monkeypatch.setattr(reader, "verify_file", refuse)
    report = pr.retire(root, "token", ["books"])
    assert not [e for e in events if e[0] == "prune"]
    assert report["ok"] is False
    assert report["datasets"]["books"]["error"] == "unverified: ValueError"


def test_no_prune_runs_when_publishing_fails(staged_retire, monkeypatch):
    events, _, root = staged_retire

    def fail(*a):
        raise pr.RetirementRefused("The pushed private commit differs from the exported files")

    monkeypatch.setattr(pr, "_publish", fail)
    with pytest.raises(pr.RetirementRefused):
        pr.retire(root, "token", ["books", "forecasts"])
    assert not [e for e in events if e[0] == "prune"]


def test_a_sparse_mount_covers_only_the_datasets_it_lists(tmp_path):
    files = dict(READER_TREE)
    files[".github/workflows/w.yml"] = """
        on: workflow_dispatch
        jobs:
          only_forecasts:
            runs-on: ubuntu-latest
            env:
              AD4_PRIVATE_ARCHIVE_READ_ROOT: /tmp/r
            steps:
              - run: python scripts/private_capture_prepare.py --private-root x --github-env --with-history forecasts
              - run: python scripts/history.py
          two:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/private_capture_prepare.py --private-root x --with-history forecasts,observations
              - run: python scripts/uses_history.py
          env_only:
            runs-on: ubuntu-latest
            env:
              AD4_PRIVATE_ARCHIVE_READ_ROOT: /tmp/r
            steps:
              - run: python scripts/history.py
    """
    root = _tree(tmp_path, files)
    assert pr.unmounted_readers(root) == []
    assert pr.unmounted_readers(root, "forecasts") == [("w.yml", "env_only", ["history"])]
    assert {j for _, j, _ in pr.unmounted_readers(root, "observations")} == {"env_only", "only_forecasts"}
    why = pr.retirable(["forecasts", "trades"], root)
    assert why["forecasts"].startswith("unmounted readers: w.yml:env_only")
    # history reads whatever it is given, and nothing here names a dataset.
    assert why["trades"].startswith("the private mount cannot check out this dataset for its readers: w.yml:")


SCAN_TREE = {
    **READER_TREE,
    # Says where rows went, and names a script in its help: neither is a read.
    "scripts/messages.py": """
        import argparse
        GONE = "those days are in data/archive"
        argparse.ArgumentParser().add_argument("--x", help="see scripts/history.py")
    """,
    # A reader that globs the source checkout, not the private mount.
    "scripts/source_reader.py": """
        import glob
        def files():
            return glob.glob("data/archive/books/*.csv.gz")
    """,
    # Callers of the generic reader, naming its dataset three ways.
    "scripts/names_books.py": """
        import history
        DATASET = "books"
        history.archive_files(DATASET)
    """,
    "scripts/names_through_a_module.py": """
        import history, names_books
        history.archived(names_books.DATASET)
    """,
    "scripts/names_nothing.py": """
        import sys, history
        history.archive_files(sys.argv[1])
    """,
    # Mounts its own complete clone (private_candidate.activate).
    "scripts/private_candidate.py": "import uses_history\n",
}


def test_only_paths_in_code_are_archive_reads(tmp_path):
    root = _tree(tmp_path, SCAN_TREE)
    reads = pr.archive_reads(root)
    assert "messages" not in reads and "mirror_only" not in reads
    assert reads["history"] == ({pr.ANY}, True)
    assert reads["source_reader"] == ({"books"}, False)
    # Help text naming a script does not launch it.
    assert pr.archive_readers(root)["messages"] == set()


def test_a_generic_reader_is_held_to_what_its_callers_name(tmp_path):
    files = dict(SCAN_TREE)
    files[".github/workflows/w.yml"] = """
        on: workflow_dispatch
        jobs:
          books_mounted:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/private_capture_prepare.py --history-only --with-history books
              - run: python scripts/names_books.py
          books_by_module:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/private_capture_prepare.py --history-only --with-history forecasts
              - run: python scripts/names_through_a_module.py
          any_dataset:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/private_capture_prepare.py --history-only --with-history books
              - run: python scripts/names_nothing.py
          source_checkout:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/private_capture_prepare.py --history-only --with-history books
              - run: python scripts/source_reader.py
          self_mounted:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/private_candidate.py
          prose:
            runs-on: ubuntu-latest
            steps:
              - run: python scripts/messages.py
    """
    root = _tree(tmp_path, files)
    assert pr.unmounted_readers(root, "books") == [
        ("w.yml", "books_by_module", ["history"]),
        ("w.yml", "source_checkout", ["source_reader (source checkout)"]),
    ]
    # Only the caller that names no constant could read forecasts.
    assert pr.unmounted_readers(root, "forecasts") == [("w.yml", "any_dataset", ["history"])]
    assert pr.unmounted_readers(root) == []


def test_private_candidate_points_every_archive_reader_at_its_own_clone(monkeypatch, tmp_path):
    """SELF_MOUNTED trusts private_candidate to mount its own clone; this
    holds activate() to that."""
    import private_candidate as candidate
    monkeypatch.syspath_prepend(str(candidate.archive.SOURCE_ROOT / "tools"))
    from wxpredict import common
    assert pr.SELF_MOUNTED == {"private_candidate"}
    monkeypatch.setattr(candidate.training, "outside_source", lambda root: root)
    monkeypatch.setattr(candidate.archive, "git", lambda *a: "c" * 40)
    monkeypatch.setattr(common, "use_root", lambda root: None)
    # setenv, not delenv: monkeypatch then restores what activate() writes.
    for key in ("MODEL", "TRAINING", "CAPTURE", "RESEARCH", "ARCHIVE_READ"):
        monkeypatch.setenv(f"AD4_PRIVATE_{key}_ROOT", "unset")
        monkeypatch.setenv(f"AD4_PRIVATE_{key}_COMMIT", "unset")
    candidate.activate(tmp_path)
    import os
    assert os.environ["AD4_PRIVATE_ARCHIVE_READ_ROOT"] == str(tmp_path)
    assert os.environ["AD4_PRIVATE_ARCHIVE_READ_COMMIT"] == "c" * 40


def test_every_reader_job_mounts_each_history_dataset_it_reads():
    """The retirement gate opens per dataset only when this holds; pinning it
    keeps a new reader job from closing it again unnoticed."""
    for dataset in sorted(pr.mountable()):
        assert pr.unmounted_readers(dataset=dataset) == [], dataset


def test_a_qualified_package_module_is_not_mistaken_for_a_same_named_one(tmp_path):
    """19 Dec: `from ptw import engine` named the bare stem `engine`, which is
    scripts/backtest/engine.py, a reader of history; the tick then looked like
    a reader of weather_history and skill_history. A module of a qualified
    package is known by its qualified name, and its own reads still count."""
    files = dict(READER_TREE)
    files["scripts/backtest/engine.py"] = "import history\n"
    files["scripts/backtest/uses_engine.py"] = "from backtest import engine\n"
    files["scripts/ptw/__init__.py"] = ""
    files["scripts/ptw/engine.py"] = "import json\n"
    files["scripts/ptw/store.py"] = "import history\n"
    files["scripts/ptw_job.py"] = "from ptw import engine\n"
    files["scripts/ptw_store_job.py"] = "from ptw.store import Store\n"
    files["scripts/ptw_import_job.py"] = "import ptw.store\n"
    reach = pr.archive_readers(_tree(tmp_path, files))
    assert reach["ptw_job"] == set(), "not the backtest's engine"
    assert reach["ptw.engine"] == set()
    assert reach["uses_engine"] == {"history"}, "the bare name still reaches the backtest module"
    assert reach["ptw_store_job"] == reach["ptw_import_job"] == reach["ptw.store"] == {"history"}


def test_a_reader_behind_an_import_cycle_is_reached_from_every_member(tmp_path):
    """A memoised walk stored cycle_b's readers while cycle_a was still on its
    stack, so cycle_b (and whatever imports it) missed history; which module
    was hit depended on set order, so CI and local runs disagreed."""
    files = dict(READER_TREE)
    files["scripts/cycle_a.py"] = "import cycle_b, history\n"
    files["scripts/cycle_b.py"] = "import cycle_a\n"
    files["scripts/via_b.py"] = "import cycle_b\n"
    reach = pr.archive_readers(_tree(tmp_path, files))
    assert reach["cycle_a"] == reach["cycle_b"] == reach["via_b"] == {"history"}


def test_a_dataset_the_mount_cannot_check_out_retires_only_while_no_job_reads_it(tmp_path):
    """trades is not in HISTORY: no job can mount it. While no enabled job
    reads it, no job misses its pruned days and it may retire. The first job
    that reads it, even one that mounts everything else, closes the gate."""
    files = {
        "scripts/private_archive_read.py": "def verify_file(p): pass\n",
        "scripts/trade_reader.py": """
            import os
            from private_archive_read import archive_root
            TRADES = os.path.join(archive_root("."), "data", "archive", "trades")
        """,
        ".github/workflows/w.yml": """
            on: workflow_dispatch
            jobs:
              off:
                if: ${{ false }}
                runs-on: ubuntu-latest
                steps:
                  - run: python scripts/trade_reader.py
        """,
    }
    root = _tree(tmp_path, files)
    assert pr.retirable(["trades", "forecasts"], root) == {"trades": None, "forecasts": None}
    _tree(root, {".github/workflows/w.yml": """
        on: workflow_dispatch
        jobs:
          reads:
            runs-on: ubuntu-latest
            env:
              AD4_PRIVATE_ARCHIVE_READ_ROOT: /tmp/r
            steps:
              - run: python scripts/private_capture_prepare.py --history-only --with-history forecasts,trades
              - run: python scripts/trade_reader.py
    """})
    why = pr.retirable(["trades", "forecasts"], root)
    assert why == {"trades": "the private mount cannot check out this dataset for its readers: w.yml:reads",
                   "forecasts": None}
