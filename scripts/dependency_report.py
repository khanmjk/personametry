#!/usr/bin/env python3
"""Read-only dependency inventory for Personametry (Python 3.11+, stdlib).

    python3 scripts/dependency_report.py --baseline 83d64f5c --json report.json
    python3 scripts/dependency_report.py --offline

Markdown goes to stdout. Fetch the baseline commit in CI before comparing.
The same registry responses are used for both snapshots. No package is installed.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import gzip
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
# Observed in Build and Deploy run 53104242779. A lower bound is not an installed version.
OBSERVED_COMMIT = "83d64f5c278c99a2d6541538ea409b3814a0c2af"
OBSERVED_PYTHON = {"pandas": "3.1.2", "openpyxl": "3.1.5", "requests": "2.34.2"}
SCOPES = ("npm runtime", "npm dev", "Python ETL")
BUCKETS = ("current", "patch", "minor", "major", "ahead", "unknown")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def inventory(ref=None):
    commit = git("rev-parse", "--verify", "--end-of-options", (ref or "HEAD") + "^{commit}")

    def read(path):
        return git("show", f"{commit}:{path}") if ref else (ROOT / path).read_text(encoding="utf-8")

    manifest = json.loads(read("dashboard/package.json"))
    lock = json.loads(read("dashboard/package-lock.json"))["packages"]
    lock.pop("", None)
    rows, direct = [], set()
    for group, scope in zip(("dependencies", "devDependencies"), SCOPES):
        for name, spec in manifest.get(group, {}).items():
            path = "node_modules/" + name
            direct.add(path)
            item = lock.get(path, {})
            rows.append(dict(scope=scope, name=name, spec=spec, version=item.get("version"),
                             source="lockfile", pinned=bool(re.fullmatch(r"=?\d+\.\d+\.\d+", spec)),
                             lock_deprecated=bool(item.get("deprecated"))))

    deprecated = {p for p, item in lock.items() if item.get("deprecated")}
    stats = dict(paths=len(lock), dev=sum(bool(p.get("dev")) for p in lock.values()),
                 transitive=len(lock.keys() - direct), deprecated=len(deprecated),
                 transitive_deprecated=len(deprecated - direct))
    stats["runtime"] = stats["paths"] - stats["dev"]
    for line in read("data/etl/requirements.txt").splitlines():
        line = line.partition("#")[0].strip()
        if not line:
            continue
        match = re.fullmatch(r"([\w.-]+)(.*)", line)
        if not match:
            raise ValueError(f"Unsupported requirement: {line}")
        name, spec = match.groups()
        spec = spec.replace(" ", "")
        pinned = bool(re.fullmatch(r"==\d+(?:\.\d+)+", spec))
        version = spec[2:] if pinned else None
        source = "requirements.txt" if pinned else "unresolved"
        if not pinned and commit == OBSERVED_COMMIT and name.lower() in OBSERVED_PYTHON:
            version, source = OBSERVED_PYTHON[name.lower()], "run 53104242779"
        rows.append(dict(scope="Python ETL", name=name, spec=spec, version=version,
                         source=source, pinned=pinned))
    return dict(commit=commit, lock=stats, direct=rows)


def stable(version):
    """Numeric final releases used here. Ignore preview tags, release candidates and dev builds."""
    if version and re.fullmatch(r"\d+(?:\.\d+){1,2}", version):
        numbers = tuple(map(int, version.split(".")))
        return numbers + (0,) * (3 - len(numbers))


def releases(data, python):
    if python:
        dates, yanked = {}, {}
        for v, files in data["releases"].items():
            if files and stable(v):
                dates[v] = min(f["upload_time_iso_8601"] for f in files)
                yanked[v] = all(f.get("yanked", False) for f in files)
        latest = max((v for v in dates if not yanked[v]), key=stable)
        return dict(latest=latest, dates=dates, yanked=yanked)
    versions = data["versions"]
    latest = data["dist-tags"].get("latest")
    if latest not in versions or not stable(latest):
        latest = max((v for v in versions if stable(v)), key=stable)
    return dict(latest=latest, dates=data.get("time", {}),
                deprecated={v: bool(m.get("deprecated")) for v, m in versions.items()})


def fetch(key):
    python, name = key
    url = (f"https://pypi.org/pypi/{quote(name, safe='')}/json" if python else
           f"https://registry.npmjs.org/{quote(name, safe='@')}")
    req = Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "Personametry-inventory/1"})
    for attempt in range(2):
        try:
            with urlopen(req, timeout=12) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            return releases(json.loads(raw), python)
        except (OSError, HTTPException, EOFError, ValueError, KeyError, TypeError) as exc:
            if attempt:
                return {"error": type(exc).__name__}
            time.sleep(1)


def bucket(current, latest):
    old, new = stable(current), stable(latest)
    if not old or not new:
        return "unknown"
    if old > new:
        return "ahead"
    return next((label for a, b, label in zip(old, new, ("major", "minor", "patch"))
                 if a != b), "current")


def registry_key(row):
    return row["scope"] == "Python ETL", row["name"]


def publication_day(timestamp):
    try:
        return date.fromisoformat(timestamp[:10])
    except (TypeError, ValueError):
        return None


def assess(snapshot, registry, today):
    for row in snapshot["direct"]:
        meta = registry[registry_key(row)]
        current, latest = row["version"], meta.get("latest")
        dates = meta.get("dates", {})
        published = publication_day(dates.get(current))
        newest = publication_day(dates.get(latest))
        row.update(latest=latest, gap=bucket(current, latest), released=published and published.isoformat(),
                   latest_released=newest and newest.isoformat(),
                   age_days=(today - published).days if published else None,
                   lag_days=(newest - published).days if published and newest else None,
                   deprecated=meta.get("deprecated", {}).get(current),
                   yanked=meta.get("yanked", {}).get(current), error=meta.get("error"))
    summary = snapshot["summary"] = {}
    for scope in (*SCOPES, "All"):
        rows = [r for r in snapshot["direct"] if scope in (r["scope"], "All")]
        gaps = Counter(r["gap"] for r in rows)
        summary[scope] = dict(total=len(rows), pinned=sum(r["pinned"] for r in rows),
                              outdated=sum(gaps[k] for k in ("patch", "minor", "major")),
                              deprecated=sum(r["deprecated"] is True for r in rows),
                              yanked=sum(r["yanked"] is True for r in rows),
                              **{k: gaps[k] for k in BUCKETS})


def markdown(report):
    print("## Dependency inventory ·", report["as_of_utc"])
    print("\n| Snapshot | npm paths | Runtime | Dev | Transitive | Deprecated | Deprecated transitive |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for label, snapshot in report["snapshots"].items():
        print(f"| {label} ({snapshot['commit'][:8]}) | {snapshot['lock']['paths']} | "
              "{runtime} | {dev} | {transitive} | {deprecated} | {transitive_deprecated} |"
              .format(**snapshot["lock"]))
    print("\nLock counts include optional platforms and repeated packages. Deprecations here use lockfile flags.")
    print("\n| Direct dependencies | Total | Exact pins | Current | Behind | Patch | Minor | Major | Ahead | Unknown | Deprecated | Yanked |")
    print("|---|" + "---:|" * 11)
    packages = {}
    for label, snapshot in report["snapshots"].items():
        for scope, counts in snapshot["summary"].items():
            print(f"| {label} · {scope} | " + " | ".join(str(counts[k]) for k in
                  ("total", "pinned", "current", "outdated", "patch", "minor", "major",
                   "ahead", "unknown", "deprecated", "yanked")) + " |")
        for row in snapshot["direct"]:
            packages.setdefault((row["scope"], row["name"]), {})[label] = row
    print("\n| Scope | Package | Baseline | Working | Latest stable | Gap | Age (days) | Lag (days) | Flags |")
    print("|---|---|---|---|---|---|---:|---:|---|")
    for (scope, name), versions in sorted(packages.items()):
        row = versions.get("Working") or versions["Baseline"]
        flags = []
        for label, r in versions.items():
            if r["deprecated"] or r.get("lock_deprecated"):
                flags.append(label + " deprecated")
            if r["yanked"]:
                flags.append(label + " yanked")
        if row["error"]:
            flags.append(row["error"])
        values = [scope, name, versions.get("Baseline", {}).get("version"),
                  versions.get("Working", {}).get("version"), row["latest"],
                  row["gap"] if "Working" in versions else "removed", row["age_days"],
                  row["lag_days"], ", ".join(flags) or None]
        print("| " + " | ".join("—" if v is None else str(v).replace("|", r"\|") for v in values) + " |")
    print("\nAge measures days since release. Lag measures days from that release to the latest stable release, "
          "using working versions or baseline for removals. Both snapshots use the same registry responses. "
          "Exact pins refer to manifests. npm versions come from the lockfile. "
          "Unpinned Python versions are unknown except for observed run 53104242779. "
          "Registry flags count confirmed deprecations and yanked releases. Check security advisories separately.")
    if report["errors"]:
        print(f"\nRegistry unavailable for {report['errors']} packages. Coverage is incomplete.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--baseline", help="Git ref to compare with the working tree")
    parser.add_argument("--json", type=Path, help="Also save machine-readable metrics")
    parser.add_argument("--offline", action="store_true", help="Report lock and manifest stats only")
    args = parser.parse_args()
    snapshots = {}
    if args.baseline:
        snapshots["Baseline"] = inventory(args.baseline)
    snapshots["Working"] = inventory()
    keys = sorted({registry_key(row) for snap in snapshots.values() for row in snap["direct"]})
    if args.offline:
        registry = {key: {"error": "offline"} for key in keys}
    else:
        with ThreadPoolExecutor(max_workers=5) as pool:
            registry = dict(zip(keys, pool.map(fetch, keys)))
    now = datetime.now(timezone.utc)
    for snap in snapshots.values():
        assess(snap, registry, now.date())
    report = dict(as_of_utc=now.isoformat(timespec="seconds"), snapshots=snapshots,
                  errors=sum("error" in meta for meta in registry.values()))
    markdown(report)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
