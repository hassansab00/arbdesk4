"""Retire live rows only after the private archive holds them, verified.

The nightly archive stopped deleting on 30 Nov, when history moved from the
public repository to the private archive (hassansab00/Arbdesk4-archive-001):
the legacy `archive` job was switched off, and the private preservation job
copies but never retires. Every live table has grown since. This restores the
two-phase archive against the PRIVATE repository, behind two locks.

`plan` (the default; runs every night) only counts. For each archive dataset
it asks that dataset's own prune function, in dry-run, how many rows tonight's
cutoff would take, and it lists every workflow job that reads archived history
without mounting the private archive. It exports, commits and deletes nothing.

`retire` deletes, and refuses unless BOTH hold:
  * the repository variable AD4_PRIVATE_RETIREMENT is `on`. Removing rows from
    the live database is Hassan's decision, and that switch is where he makes
    it. The workflow passes the variable through; nothing here sets it;
  * the dataset's readers can see it. A job that reads archived days from its
    own public checkout would, after a private-only prune, fail
    (weather_history raises StaleCheckout) or miss those days. The private
    mount is sparse, so a dataset retires only when every reader job's mount
    lists it, and only datasets the mount can check out at all; any other
    dataset is skipped and named in the report.

Then, per dataset, the existing archive_observations two phases, unchanged:
export into a fresh private clone and read the file back off disk; commit and
push the files with their receipts; read the pushed commit back and verify
every new file through the production reader; and only then prune, with the
exact row count, refused by the database if anything moved.

Physical space: a prune frees pages for reuse. It does not shrink the files
the plan's size limit counts. That needs a table rewrite, a separate step.
"""
import argparse
import ast
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SOURCE = Path(__file__).resolve().parents[1]
SWITCH = "AD4_PRIVATE_RETIREMENT"
MOUNT = "AD4_PRIVATE_ARCHIVE_READ_ROOT"
# A job that runs this prepares the private mount and writes MOUNT into its
# environment (scripts/private_capture_prepare.py).
MOUNTER = "private_capture_prepare"
CODE_DIRS = ("scripts", "scripts/backtest", "tools", "tools/wxpredict")
SCRIPT = re.compile(r"(?:scripts|tools)/[\w/]+\.py")


class RetirementRefused(RuntimeError):
    pass


# --------------------------------------------------------------------------
# which jobs read archived history without the private mount
# --------------------------------------------------------------------------

def _modules(root):
    found = {}
    for base in CODE_DIRS:
        for path in sorted((root / base).glob("*.py")):
            found.setdefault(path.stem, path)
    return found


def _edges(path, modules):
    """Local modules this file imports or launches by path."""
    text = path.read_text(encoding="utf-8")
    names = set()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = None
    for node in ast.walk(tree) if tree else ():
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.update(alias.name.split("."))
        elif isinstance(node, ast.ImportFrom):
            names.update((node.module or "").split("."))
            names.update(alias.name for alias in node.names)
    # A script started as a subprocess or through runpy is a reader too:
    # scripts/forecast_backfill_job.py starts scripts/ingest_forecasts.py.
    # Only string values in code count; a docstring or comment that names a
    # script does not run it.
    docstrings = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)} if tree else set()
    for node in ast.walk(tree) if tree else ():
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in docstrings):
            names.update(Path(m).stem for m in SCRIPT.findall(node.value))
    return {n for n in names if n in modules and modules[n] != path}


def archive_readers(root=SOURCE):
    """Modules that read archived history, and what each one reaches.

    A direct reader is a module that verifies files through
    private_archive_read; the private_* modules are the archive's own writers
    and provers. Everything that imports or launches a direct reader, at any
    depth, reads archived history. This over-counts rather than misses: a
    module that only shares an import with a reader is still listed.
    """
    root = Path(root)
    modules = _modules(root)
    graph = {name: _edges(path, modules) for name, path in modules.items()}
    direct = {n for n, deps in graph.items()
              if "private_archive_read" in deps and not n.startswith("private_")}
    reach = {}

    def visit(name, stack):
        if name in reach:
            return reach[name]
        if name in stack:
            return set()
        stack.add(name)
        found = {name} if name in direct else set()
        for dep in graph.get(name, ()):
            found |= visit(dep, stack)
        stack.discard(name)
        reach[name] = found
        return found

    for name in modules:
        visit(name, set())
    return reach


HISTORY_ARG = re.compile(r"--with-history\s+['\"]?([\w,]+)")


def mountable():
    """Datasets the private mount can check out for a reader job."""
    from private_capture_prepare import HISTORY
    return set(HISTORY)


def unmounted_readers(root=SOURCE, dataset=None):
    """[(workflow, job, [reader modules])] for every enabled job that runs a
    script reaching archived history but would not see `dataset`'s private
    files: it prepares no private mount listing that dataset in
    --with-history. With no dataset, jobs with no private mount at all.

    Per dataset, because the mount is sparse: tick.yml mounts only
    `forecasts`, so its readers would miss pruned observations even though
    it is mounted. A job is held to every dataset whether or not it reads
    that one, which refuses more than it must and never less.
    """
    import yaml

    root = Path(root)
    reach = archive_readers(root)
    found = []
    for workflow in sorted((root / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(workflow.read_text(encoding="utf-8")) or {}
        top = doc.get("env") or {}
        for name, job in (doc.get("jobs") or {}).items():
            if str(job.get("if", "")).replace(" ", "") in ("${{false}}", "False"):
                continue
            text = yaml.safe_dump(job, width=10**6)
            env = {**top, **(job.get("env") or {})}
            covered = {d for m in HISTORY_ARG.findall(text) for d in m.split(",") if d}
            if dataset is None:
                if MOUNT in env or MOUNTER in text:
                    continue
            elif MOUNTER in text and dataset in covered:
                continue
            hits = set()
            for script in SCRIPT.findall(text):
                # This job is the writer; it verifies files against the
                # commit it pushed, never against a reader mount.
                if Path(script).stem != Path(__file__).stem:
                    hits |= reach.get(Path(script).stem, set())
            if hits:
                found.append((workflow.name, name, sorted(hits)))
    return found


def retirable(names, root=SOURCE):
    """{dataset: None if it may retire, else why not}."""
    allowed = mountable()
    out = {}
    for name in names:
        if name not in allowed:
            out[name] = "the private mount cannot check out this dataset for its readers"
            continue
        jobs = unmounted_readers(root, name)
        out[name] = None if not jobs else "unmounted readers: " + ", ".join(f"{w}:{j}" for w, j, _ in jobs)
    return out


# --------------------------------------------------------------------------
# plan: counts only
# --------------------------------------------------------------------------

def plan(now=None):
    """What tonight's cutoffs would take, per dataset, by dry-run prune."""
    import archive_observations as ao

    datasets = {}
    for name in sorted(ao.TABLES):
        spec = ao.TABLES[name]
        try:
            keep_days, pressure = ao.effective_keep_days(spec)
            cutoff = ao.cutoff_for(spec, keep_days, now)
            probe = ao._rpc(spec["prune_rpc"], {"p_keep_days": keep_days,
                                                "p_before": cutoff.isoformat(),
                                                "p_expected_rows": None, "p_dry_run": True})
            if isinstance(probe, list):
                probe = probe[0] if probe else {}
            probe = probe or {}
            datasets[name] = {"table": spec["table"], "keep_days": keep_days,
                              "cutoff": cutoff.isoformat(), "ok": bool(probe.get("ok")),
                              "would_delete": probe.get("would_delete"),
                              "refused": None if probe.get("ok") else probe.get("error")}
        except Exception as exc:                       # noqa: BLE001 - one dataset each
            datasets[name] = {"table": spec["table"], "ok": False,
                              "refused": f"{type(exc).__name__}"[:80]}
    return datasets


# --------------------------------------------------------------------------
# retire: export, commit, verify, then prune
# --------------------------------------------------------------------------

def _changed(root, git):
    """Archive files and the index that differ from HEAD.

    The pending record stays on the runner, as it always has (the source
    repository ignores it): the export and the prune run in one process, and
    a prune that never ran is found the next night from the index and the
    ingest log (archive_observations.finish_stranded_export).
    """
    import archive_observations as ao
    from private_archive_snapshot import INDEX

    # Not `status --porcelain`: its status column can start with a space, and
    # the private git helper strips its output.
    scope = ("--", ao.REPO_ARCHIVE, INDEX)
    paths = []
    for line in git(root, "diff", "--name-status", "--no-renames", "HEAD", *scope).splitlines():
        status, _, relative = line.partition("\t")
        if status != "M":
            raise RetirementRefused("An archive file was removed or renamed; nothing is pruned")
        paths.append(relative)
    paths += git(root, "ls-files", "--others", "--exclude-standard", *scope).splitlines()
    return sorted(p for p in paths if p != ao.PENDING)


def _publish(root, token, destination, paths, message):
    """Commit `paths` with their receipts, push, and prove the remote has them."""
    import private_archive_incremental as incremental
    import private_archive_snapshot as private
    import private_archive_read as reader

    env = private.git_environment(incremental.DESTINATION, token)
    receipt = incremental.checked_inventory(root)
    for relative in paths:
        receipt["files"][relative] = private.file_receipt(private.checked_path(root, relative))
    receipt["private_readers_verified"] = True
    receipt["live_retirement_allowed"] = True
    receipt["retirement_updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    (root / private.RECEIPT).write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    paths = [*paths, private.RECEIPT]
    private.validate_destination(root, incremental.DESTINATION, token, require_clean=False)
    private.git(root, "add", "--", *paths, env=env)
    private.git(root, "-c", "user.name=ArbDesk4 archive", "-c",
                "user.email=archive@users.noreply.github.com", "commit", "-m", message, env=env)
    private.git(root, "push", "origin", f"HEAD:refs/heads/{destination['branch']}", env=env)
    private.git(root, "fetch", "--quiet", "origin", f"refs/heads/{destination['branch']}", env=env)
    remote = private.git(root, "rev-parse", "FETCH_HEAD")
    if (remote != private.git(root, "rev-parse", "HEAD")
            or private.git(root, "diff", "--name-only", "HEAD", "FETCH_HEAD", "--", *paths)):
        raise RetirementRefused("The pushed private commit differs from the exported files")
    # The same check every reader runs, against the pushed commit.
    reader._inventory.cache_clear()
    for relative in paths:
        if relative != private.RECEIPT:
            reader.verify_file(root / relative, root=root, commit=remote)
    return remote


def retire(root, token, names, *, now=None):
    """Export, publish, then prune each dataset. Returns a per-dataset report."""
    import archive_observations as ao
    import private_archive_incremental as incremental
    import private_archive_snapshot as private

    if os.environ.get(SWITCH) != "on":
        raise RetirementRefused(f"{SWITCH} is not on; rows leave the live database only on Hassan's decision")
    why = retirable(names)
    refused = {n: r for n, r in why.items() if r}
    names = [n for n in names if not why[n]]
    if not names:
        raise RetirementRefused("No dataset may retire yet; " + "; ".join(
            f"{n}: {r}" for n, r in sorted(refused.items())))
    root = Path(root).resolve()
    destination = private.validate_destination(root, incremental.DESTINATION, token)
    env = private.git_environment(incremental.DESTINATION, token)
    private.git(root, "fetch", "--quiet", "origin", f"refs/heads/{destination['branch']}", env=env)
    if private.git(root, "rev-parse", "HEAD") != private.git(root, "rev-parse", "FETCH_HEAD"):
        raise RetirementRefused("Private checkout is stale; use a fresh checkout")
    incremental.checked_inventory(root)
    os.environ.update(AD4_PRIVATE_ARCHIVE_ROOT=str(root),
                      AD4_PRIVATE_ARCHIVE_BRANCH=destination["branch"])
    args = argparse.Namespace(keep_days=None, commit=True)
    # START FROM AN EMPTY PENDING RECORD, as the source checkout always did
    # (it ignores the file). The private archive carries a copy committed
    # from 17 Nov exports whose prunes never ran. A prune runs only on what
    # this run exported or re-queued; finish_stranded_export re-queues an
    # unpruned file from the index after checking the database still holds
    # exactly its rows.
    ao.save_pending({})

    report = {n: {"refused": r} for n, r in refused.items()}
    for name in names:
        try:
            report[name] = {"export_rc": ao.export_one(ao.TABLES[name], name, args)}
        except Exception as exc:                       # noqa: BLE001 - one dataset each
            report[name] = {"export_rc": 1, "error": type(exc).__name__}

    def git(r, *a):
        return private.git(r, *a, env=env)

    paths = _changed(root, git)
    if paths:
        remote = _publish(root, token, destination, paths,
                          "Archive rows before live retirement")
    else:
        # Nothing new to publish. A dataset can still be queued: when an
        # earlier run pushed its file and stopped before the prune,
        # finish_stranded_export re-queues that committed file. HEAD equals
        # the remote branch (checked above), so it is the commit to verify at.
        remote = private.git(root, "rev-parse", "HEAD")

    import private_archive_read as reader
    reader._inventory.cache_clear()
    pending = ao.load_pending()
    for name in names:
        if report[name]["export_rc"] != 0 or name not in pending:
            continue
        # Every queued file, new or re-queued, passes the readers' own check
        # at the pushed commit before a row leaves the database. A file the
        # private receipt does not list is not pruned.
        try:
            reader.verify_file(root / pending[name]["file"], root=root, commit=remote)
        except Exception as exc:                       # noqa: BLE001 - one dataset each
            report[name].update(prune_rc=1, error=f"unverified: {type(exc).__name__}")
            continue
        try:
            report[name]["prune_rc"] = ao.prune_one(ao.TABLES[name], name, args)
        except Exception as exc:                       # noqa: BLE001 - one dataset each
            report[name].update(prune_rc=1, error=type(exc).__name__)

    ok = all(report[n]["export_rc"] == 0 and report[n].get("prune_rc", 0) == 0 for n in names)
    return {"ok": ok, "remote_commit": remote, "datasets": report}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "retire"), nargs="?", default="plan")
    parser.add_argument("--private-root", help="a new directory for the private clone (retire)")
    parser.add_argument("--tables", default="all")
    args = parser.parse_args(argv)

    from common import log_run
    unmounted = unmounted_readers()
    result = {"mode": args.mode, "switch": os.environ.get(SWITCH) == "on",
              "unmounted_readers": [f"{w}:{j}" for w, j, _ in unmounted]}
    if args.mode == "plan":
        result["datasets"] = plan()
        for name, why in retirable(sorted(result["datasets"])).items():
            result["datasets"][name]["retirable"] = why is None
            result["datasets"][name]["not_retirable_because"] = why
        result["would_delete"] = sum(int(d.get("would_delete") or 0)
                                     for d in result["datasets"].values())
        log_run("private_retirement", "ok", 0, {k: v for k, v in result.items() if k != "datasets"}
                | {"datasets": {n: {k: d.get(k) for k in ("would_delete", "refused", "retirable")}
                                for n, d in result["datasets"].items()}})
        print(json.dumps(result, sort_keys=True, default=str))
        return 0

    import archive_observations as ao
    import private_archive_incremental as incremental
    import private_archive_snapshot as private

    names = sorted(ao.TABLES) if args.tables == "all" else args.tables.split(",")
    if any(n not in ao.TABLES for n in names) or len(set(names)) != len(names):
        print(json.dumps({"ok": False, "reason": "Select distinct archive datasets"}))
        return 1
    token = os.environ.get("AD4_PRIVATE_ARCHIVE_TOKEN", "")
    try:
        if os.environ.get(SWITCH) != "on":
            raise RetirementRefused(f"{SWITCH} is not on")
        if not any(why is None for why in retirable(names).values()):
            raise RetirementRefused("No requested dataset may retire yet")
        root = Path(args.private_root or "").resolve()
        if (not token or not args.private_root or root.exists()
                or root.is_relative_to(SOURCE) or SOURCE.is_relative_to(root)):
            raise RetirementRefused("Require a runtime token and a new private root outside source")
        clone = subprocess.run(["git", "clone", "--depth", "1", "--no-tags",
                                f"https://github.com/{incremental.DESTINATION}.git", str(root)],
                               env=private.git_environment(incremental.DESTINATION, token),
                               capture_output=True, timeout=600)
        if clone.returncode:
            raise RetirementRefused("Private clone failed; nothing exported or pruned")
        result.update(retire(root, token, names))
    except RetirementRefused as exc:
        result.update(ok=False, reason=str(exc))
    except Exception as exc:                           # noqa: BLE001 - never leak bodies
        result.update(ok=False, reason=f"Retirement failed ({type(exc).__name__}); see private receipts")
    log_run("private_retirement", "ok" if result.get("ok") else "attention", 0,
            {k: v for k, v in result.items()})
    print(json.dumps(result, sort_keys=True, default=str))
    return int(not result.get("ok"))


if __name__ == "__main__":
    sys.exit(main())
