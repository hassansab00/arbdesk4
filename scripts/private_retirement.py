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
    lists it. A dataset the mount cannot check out retires only while no
    enabled job reads it at all; a refused dataset is skipped and named, with
    the jobs that read it, in the report.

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
import functools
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
# Packages known only by their qualified names ("ptw.engine"), never by a
# bare stem: scripts/ptw/engine.py is not scripts/backtest/engine.py, and
# `from ptw import engine` must not reach the backtest's history readers
# (19 Dec: that false match made the tick look like a reader of
# weather_history and skill_history).
QUALIFIED_PACKAGES = ("scripts/ptw", "scripts/freeze_ledger")
# Scripts that point every reader they run at their own complete private
# clone: private_candidate.activate sets AD4_PRIVATE_ARCHIVE_READ_ROOT to the
# depth-1 clone it works in, which holds every archived dataset. A test pins
# that, so this list cannot outlive the code that earns it.
SELF_MOUNTED = {"private_candidate"}
SCRIPT = re.compile(r"(?:scripts|tools)/[\w/]+\.py")


# Keyword arguments that hold prose for a person, never a path to run.
PROSE_KEYWORDS = {"help", "description", "epilog"}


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
    for base in QUALIFIED_PACKAGES:
        package = Path(base).name
        for path in sorted((root / base).glob("*.py")):
            found.setdefault(package if path.stem == "__init__" else package + "." + path.stem, path)
    return found


def _qualified(module):
    """True when `module` names one of QUALIFIED_PACKAGES or a module in it."""
    return bool(module) and module.split(".")[0] in {Path(b).name for b in QUALIFIED_PACKAGES}


def _prefixes(module):
    parts = module.split(".")
    return {".".join(parts[:i]) for i in range(1, len(parts) + 1)}


@functools.lru_cache(maxsize=4096)
def _parse(path_text, mtime_ns, size):
    try:
        return ast.parse(Path(path_text).read_text(encoding="utf-8"))
    except SyntaxError:
        return None


def _parsed(path):
    """The file's syntax tree, or None. Cached by path, mtime and size: the
    scan reads each module several times. Callers must not change it."""
    return _parse(*_stat_key(path))


def _docstrings(tree):
    return {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)} if tree else set()


def _stat_key(path):
    stat = Path(path).stat()
    return str(path), stat.st_mtime_ns, stat.st_size


@functools.lru_cache(maxsize=4096)
def _named(path_text, mtime_ns, size):
    """Module and script names this file imports or launches by path."""
    tree = _parse(path_text, mtime_ns, size)
    names = set()
    for node in ast.walk(tree) if tree else ():
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.update(_prefixes(alias.name) if _qualified(alias.name) else alias.name.split("."))
        elif isinstance(node, ast.ImportFrom) and not node.level and _qualified(node.module):
            names.update(_prefixes(node.module))
            names.update(node.module + "." + alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update((node.module or "").split("."))
            names.update(alias.name for alias in node.names)
    # A script started as a subprocess or through runpy is a reader too:
    # scripts/forecast_backfill_job.py starts scripts/ingest_forecasts.py.
    # Only string values in code count; a docstring, a comment or an
    # argparse help text that names a script does not run it.
    docstrings = _docstrings(tree)
    for node in ast.walk(tree) if tree else ():
        if isinstance(node, ast.keyword) and node.arg in PROSE_KEYWORDS:
            docstrings.update(id(n) for n in ast.walk(node.value))
    for node in ast.walk(tree) if tree else ():
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in docstrings):
            names.update(Path(m).stem for m in SCRIPT.findall(node.value))
    return frozenset(names)


def _edges(path, modules):
    """Local modules this file imports or launches by path."""
    return {n for n in _named(*_stat_key(path)) if n in modules and modules[n] != path}


# A path into the archive named in code: data/archive/<dataset>, or the
# os.path.join("data", "archive", <dataset>) spelling. With no constant
# dataset after it (f"data/archive/{name}", a variable), the reader could
# read any dataset.
ARCHIVE_PATH = re.compile(r"data/archive(?:/(\w*))?")
ANY = "*"
# Writers of the archive, not readers of history: the exporter and the
# private_* modules (skipped by name below).
WRITERS = {"archive_observations", "private_retirement"}


def _archive_reads(path):
    return set(_archive_reads_cached(*_stat_key(path)))


@functools.lru_cache(maxsize=4096)
def _archive_reads_cached(path_text, mtime_ns, size):
    """{dataset or ANY} this file reads from data/archive, from its code.

    Only string values in code count, as in _edges, and only ones shaped like
    a path: a docstring or a message that says where rows went ("those days
    are in data/archive") is not a read.
    """
    tree = _parse(path_text, mtime_ns, size)
    if tree is None:
        return frozenset()
    skip = _docstrings(tree)
    found = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in skip and not re.search(r"\s", node.value)):
            for match in ARCHIVE_PATH.finditer(node.value):
                found.add(match.group(1) or ANY)
        elif isinstance(node, ast.Call):
            args = node.args
            for i in range(len(args) - 1):
                pair = [a.value if isinstance(a, ast.Constant) else None for a in args[i:i + 2]]
                if pair == ["data", "archive"]:
                    nxt = args[i + 2] if i + 2 < len(args) else None
                    found.add(nxt.value if isinstance(nxt, ast.Constant)
                              and isinstance(nxt.value, str) else ANY)
    return frozenset(found)


# weather_history's functions that take an archive dataset by name. Its
# read() takes a source name and maps it through SOURCES to its own
# datasets, which are constants in weather_history itself.
DATASET_CALLS = {"archive_files", "archived", "prune_boundary"}


def _constants(tree):
    """{NAME: "value"} for module-level string assignments."""
    out = {}
    for node in getattr(tree, "body", ()):
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = node.value.value
    return out


def _named_datasets(path, datasets, modules, calls=True):
    """Archive datasets this file names for a generic reader, or {ANY}.

    A generic reader (weather_history) joins data/archive with whatever
    dataset its caller passes. So what it reads in a job is what the job's
    code names: the dataset constants in each caller. A caller that passes
    a dataset this cannot resolve to a constant could read any of them.
    The reader's own calls (`calls=False`) pass its own SOURCES datasets,
    which are constants in it.
    """
    tree = _parsed(path)
    if tree is None:
        return {ANY}
    skip = _docstrings(tree)
    found = {n.value for n in ast.walk(tree)
             if isinstance(n, ast.Constant) and isinstance(n.value, str)
             and id(n) not in skip and n.value in datasets}
    local = _constants(tree)
    for node in ast.walk(tree) if calls else ():
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if called not in DATASET_CALLS:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            value = arg.value
        elif isinstance(arg, ast.Name):
            value = local.get(arg.id)
        elif (isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name)
              and arg.value.id in modules):
            other = _parsed(modules[arg.value.id])
            value = _constants(other).get(arg.attr) if other else None
        else:
            value = None
        found.add(value if value in datasets else ANY)
    return found


def archive_reads(root=SOURCE):
    """{module: (datasets, private_aware)} for every module that reads data/archive.

    `private_aware` means it imports private_archive_read, whose archive_root
    points it at the private mount. A module that globs data/archive itself
    reads the source checkout, which a private-only prune leaves behind.
    """
    root = Path(root)
    modules = _modules(root)
    out = {}
    for name, path in modules.items():
        if name.startswith("private_") or name in WRITERS:
            continue
        reads = _archive_reads(path)
        if reads:
            out[name] = (reads, "private_archive_read" in _edges(path, modules))
    return out


def archive_readers(root=SOURCE):
    """Modules that read archived history, and which readers each one reaches.

    A direct reader names a data/archive path in its code (archive_reads).
    Everything that imports or launches a direct reader, at any depth, reads
    archived history. This over-counts rather than misses: a module that
    only shares an import with a reader is still listed.
    """
    root = Path(root)
    modules = _modules(root)
    graph = {name: _edges(path, modules) for name, path in modules.items()}
    direct = set(archive_reads(root))
    # One walk per module. A memoised depth-first walk is wrong on import
    # cycles: a module first reached while a cycle member is on the stack
    # stores what it saw then, without that member's readers, and the result
    # depended on set order, i.e. on PYTHONHASHSEED.
    reach = {}
    for start in modules:
        seen, todo = set(), [start]
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(graph.get(name, ()))
        reach[start] = seen & direct
    return reach


HISTORY_ARG = re.compile(r"--with-history\s+['\"]?([\w,]+)")


def mountable():
    """Datasets the private mount can check out for a reader job."""
    from private_capture_prepare import HISTORY
    return set(HISTORY)


def unmounted_readers(root=SOURCE, dataset=None):
    """[(workflow, job, [reader modules])] for every enabled job that would
    miss `dataset`'s pruned days. With no dataset: jobs that reach a reader
    of any exported dataset and prepare no private mount at all.

    For a dataset, a job is named when a script it runs reaches a module that
    reads that dataset (or any dataset) from data/archive, and either
      * its private mount does not list the dataset in --with-history (the
        mount is sparse: tick.yml mounts only `forecasts`), or
      * that module reads the source checkout instead of the mount; it is
        named with "(source checkout)" after it.
    """
    import yaml

    root = Path(root)
    reach = archive_readers(root)
    reads = archive_reads(root)
    modules = _modules(root)
    graph = {name: _edges(path, modules) for name, path in modules.items()}
    from archive_observations import TABLES
    names = set(TABLES)
    named = {}

    def closure(start):
        seen, todo = set(), [start]
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(graph.get(name, ()))
        return seen

    def datasets(reader, reached):
        """What `reader` reads in a job that reaches `reached` modules."""
        own = reads[reader][0]
        if ANY not in own:
            return own
        # A generic reader reads what it and its callers in this job name.
        out = set(own - {ANY})
        for module in reached:
            if module == reader or reader in graph.get(module, ()):
                if module not in named:
                    named[module] = _named_datasets(modules[module], names, modules,
                                                    calls=module != reader)
                out |= named[module]
        # Nothing in the job names a dataset: it could read any of them.
        return out or {ANY}

    found = []
    for workflow in sorted((root / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(workflow.read_text(encoding="utf-8")) or {}
        top = doc.get("env") or {}
        for name, job in (doc.get("jobs") or {}).items():
            if str(job.get("if", "")).replace(" ", "") in ("${{false}}", "False"):
                continue
            text = yaml.safe_dump(job, width=10**6)
            env = {**top, **(job.get("env") or {})}
            # Only what the mount can check out: private_capture_prepare
            # refuses any other name, so listing one covers nothing.
            covered = {d for m in HISTORY_ARG.findall(text) for d in m.split(",") if d} & mountable()
            hits, reached = set(), set()
            for script in SCRIPT.findall(text):
                # This job is the writer; it verifies files against the
                # commit it pushed, never against a reader mount.
                stem = Path(script).stem
                if stem != Path(__file__).stem and stem not in SELF_MOUNTED:
                    hits |= reach.get(stem, set())
                    reached |= closure(stem)
            if dataset is None:
                # Only datasets the exporter archives can be retired; a
                # reader of another folder (paper_desks) is not at risk.
                hits = {h for h in hits if datasets(h, reached) & (names | {ANY})}
                if hits and not (MOUNT in env or MOUNTER in text):
                    found.append((workflow.name, name, sorted(hits)))
                continue
            hits = {h for h in hits if {dataset, ANY} & datasets(h, reached)}
            mounted = MOUNTER in text and dataset in covered
            blocked = sorted(h if reads[h][1] else f"{h} (source checkout)"
                             for h in hits if not (mounted and reads[h][1]))
            if blocked:
                found.append((workflow.name, name, blocked))
    return found


def retirable(names, root=SOURCE):
    """{dataset: None if it may retire, else why not}.

    A dataset may retire when no enabled job would miss its pruned days: every
    job that reaches a reader of it mounts it from the private archive. A
    dataset the mount cannot check out (it is not in HISTORY) therefore
    retires only while no job reads it at all; the first job that does closes
    the gate again, naming itself, until the mount learns the dataset.
    Readers outside the jobs read the private archive directly: the web app
    through /api/private-archive, a session through the same mount.
    """
    allowed = mountable()
    out = {}
    for name in names:
        jobs = unmounted_readers(root, name)
        if not jobs:
            out[name] = None
            continue
        named = ", ".join(f"{w}:{j}" for w, j, _ in jobs)
        out[name] = (f"unmounted readers: {named}" if name in allowed else
                     f"the private mount cannot check out this dataset for its readers: {named}")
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


# PRUNE ORDER. Every dataset exports first, from one state of the database;
# then the prunes run. A prune that changes another dataset's set must run
# after that dataset's own prune, or the other prune finds a different count
# from the file it exported and refuses - which is what happened on 14 Dec:
#   books deletes book_snapshots rows that ladders exported   -> ladders first
#   edges frees the band_probabilities and book_snapshots
#   rows its prices held                                       -> probabilities
#                                                                 and books first
#   signal_inputs takes decision_inputs, which puts the signal
#   into signal_payloads' set (26 Dec)                         -> signal_payloads
#                                                                 first
#   checkpoint_rows deletes calls whose context keys
#   checkpoint_context_payloads exported (27 Dec)              -> checkpoint_context_
#                                                                 payloads first
#   any prune that takes a row naming a model version, and
#   model_configs, which empties one's config, puts labels into
#   model_labels' set (26 Dec: 14,733 exported, 14,936 after
#   probabilities went, refused)                              -> model_labels
#                                                                before all
PRUNE_FIRST = ("model_labels",)
PRUNE_BEFORE = {"ladders": ("books",), "books": ("edges",), "probabilities": ("edges",),
                "signal_payloads": ("signal_inputs",),
                "checkpoint_context_payloads": ("checkpoint_rows",)}


def prune_order(names):
    """`names` in name order, except that PRUNE_FIRST leads and each dataset in
    PRUNE_BEFORE comes before the datasets whose prunes would move its set."""
    order = sorted(names, key=lambda n: (n not in PRUNE_FIRST, n))
    moved = True
    while moved:
        moved = False
        for first, laters in PRUNE_BEFORE.items():
            if first not in order:
                continue
            for later in laters:
                if later in order and order.index(later) < order.index(first):
                    order.remove(first)
                    order.insert(order.index(later), first)
                    moved = True
    return order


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
    for name in prune_order(names):
        if report[name]["export_rc"] != 0 or name not in pending:
            continue
        # Every queued file, new or re-queued, passes the readers' own check
        # at the pushed commit before a row leaves the database. A file the
        # private receipt does not list is not pruned.
        try:
            for queued in [pending[name]["file"], *(o["file"] for o in pending[name].get("also", []))]:
                reader.verify_file(root / queued, root=root, commit=remote)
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
