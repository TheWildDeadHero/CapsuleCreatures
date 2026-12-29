#!/usr/bin/env python3
"""!What changed since the previous release, for the release notes, and the check that a project made with the
previous release can be upgraded (D-41).

Nothing is tracked between releases: everything is worked out here, when a release is made, from the two
umbrella commits (this one and the previous release tag) and the engine and toolkit commits each pins.

- Formats: every "capsule.<kind>/<version>" text in the engine's tools/, apps/ and samples/ and the
  toolkit's editor/capsule_studio/ (tests and the steps themselves left out) is a format of that release;
  each kind's newest version is the one it writes. A kind whose version went up must have an upgrade step
  for every version between the two releases (engine/tools/migrations/steps/); --check-steps fails when one
  is missing, so no release can leave the previous release's projects behind.
- Engine headers (include/): listed, since the C++ a game adds is not upgraded by the steps.
- How many commits the umbrella, the engine and the toolkit gained, each with a link to GitHub's comparison (the
  commit subjects are working notes and stay out of the notes).

Usage: release_changes.py --version VERSION [--previous TAG] [--out FILE] [--check-steps]

The previous release is the newest umbrella tag in the version format that sorts before VERSION (calendar versions
sort as text). With none (the first release), the section says so and nothing is checked. Prints the section (or
writes it to FILE) and exits 0; exits 1 with --check-steps when a step is missing, 2 when the history needed is
not there (run it in a full clone: git fetch --tags, git submodule update --init).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

## A release tag (D-10): YYYY.MM.DD.MMMM.
VERSION_TAG = re.compile(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}\.[0-9]{4}")
## A format text in the sources.
SCHEMA_TEXT = r"capsule\.[a-z_-]+/[0-9]+"
## The same, split into kind and version.
SCHEMA_PARTS = re.compile(r"(?P<kind>capsule\.[a-z_-]+)/(?P<version>[0-9]+)")
## The submodules, by folder.
ENGINE = "engine"
TOOLKIT = "toolkit"
## Where each submodule's formats are named (tests hold old and invented formats on purpose).
FORMAT_PATHS = {ENGINE: ["tools", "apps", "samples"], TOOLKIT: ["editor/capsule_studio"]}
## Pathspecs left out: every tests folder (old and invented formats on purpose) and the upgrade steps (which name
## the versions they join, examples included; the tools they upgrade for name every current format themselves).
EXCLUDED = [":(exclude,glob)**/tests/**", ":(exclude,glob)**/migrations/**"]
## The engine's public headers (what a game's own C++ includes).
HEADERS = "include"
## The engine's tools folder (the migrations package is imported from it).
ENGINE_TOOLS = Path(ENGINE) / "tools"
## Between git diff --name-status's status letter and the path.
TAB = "\t"
## git grep's exit status when nothing matched.
GREP_NO_MATCH = 1

## Exit status: a step is missing (--check-steps).
EXIT_MISSING = 1
## Exit status: the history needed is not in this clone.
EXIT_NO_HISTORY = 2


class HistoryError(Exception):
   """!A commit or tag the comparison needs is not in this clone."""


def git(repo: Path, *args: str, ok: Iterable[int] = (0,)) -> str:
   """!Runs git in a repository.
   @param repo  the repository's folder
   @param args  git's arguments
   @param ok    exit statuses that are not failures
   @return its output
   @throws HistoryError when it fails
   """
   done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
   if done.returncode not in ok:
      raise HistoryError(f"git {' '.join(args)} in {repo}: {done.stderr.strip()}")
   return done.stdout


def previous_release(root: Path, version: str) -> str | None:
   """!The newest release tag before a version.
   @param root     the umbrella
   @param version  this release
   @return the tag, or None for the first release
   """
   tags = [t for t in git(root, "tag", "--list").split() if VERSION_TAG.fullmatch(t) and t < version]
   return max(tags) if tags else None


def pinned(root: Path, ref: str, sub: str) -> str:
   """!The commit an umbrella commit pins a submodule at, fetched into the submodule when it is not there yet.
   @param root  the umbrella
   @param ref   the umbrella commit or tag
   @param sub   the submodule's folder
   @return the commit
   """
   sha = git(root, "rev-parse", f"{ref}:{sub}").strip()
   repo = root / sub
   if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{sha}^{{commit}}"],
                     capture_output=True).returncode != 0:
      git(repo, "fetch", "--quiet", "origin", sha)
   return sha


def web_page(root: Path, repo: str) -> str:
   """!A repository's page on GitHub, from the address it is cloned from.
   @param root  the umbrella
   @param repo  "." for the umbrella itself, or a submodule's folder
   @return the address without ".git"
   """
   if repo == ".":
      url = git(root, "remote", "get-url", "origin")
   else:
      url = git(root, "config", "-f", ".gitmodules", f"submodule.{repo}.url")
   return url.strip().removesuffix(".git")


def newest_formats(repo: Path, sha: str, paths: Sequence[str]) -> dict[str, int]:
   """!Each format kind's newest version named in a commit's sources.
   @param repo   the repository
   @param sha    the commit
   @param paths  folders searched
   @return kind -> version
   """
   text = git(repo, "grep", "-ohE", SCHEMA_TEXT, sha, "--", *paths, *EXCLUDED, ok=(0, GREP_NO_MATCH))
   out: dict[str, int] = {}
   for match in SCHEMA_PARTS.finditer(text):
      kind, version = match.group("kind"), int(match.group("version"))
      out[kind] = max(version, out.get(kind, version))
   return out


def load_migrations(root: Path) -> ModuleType:
   """!The engine's migrations package, from this checkout.
   @param root  the umbrella
   @return the module
   """
   sys.path.insert(0, str(root / ENGINE_TOOLS))
   import migrations
   return migrations


@dataclass
class Report:
   """!The comparison of two releases.

   @var previous  the previous release (None for the first)
   @var raised    kind -> (previous version, this version)
   @var added     kind -> version
   @var dropped   kind -> previous version
   @var missing   "kind/version" texts with no step to the next version
   @var steps     "kind: N -> N + 1 (summary)" lines of the steps that cover the raised kinds
   @var headers   the engine headers' changes ("M\tinclude/...")
   @var commits   repository -> (commit count, its page on GitHub)
   """
   previous: str | None
   raised: dict[str, tuple[int, int]] = field(default_factory=dict)
   added: dict[str, int] = field(default_factory=dict)
   dropped: dict[str, int] = field(default_factory=dict)
   missing: list[str] = field(default_factory=list)
   steps: list[str] = field(default_factory=list)
   headers: list[str] = field(default_factory=list)
   commits: dict[str, tuple[int, str]] = field(default_factory=dict)


def compare(root: Path, version: str, previous: str | None) -> Report:
   """!Compares this checkout (HEAD) with the previous release.
   @param root      the umbrella
   @param version   this release
   @param previous  the previous release tag, or None to find it
   @return the Report
   """
   previous = previous or previous_release(root, version)
   report = Report(previous)
   if previous is None:
      return report
   old: dict[str, int] = {}
   new: dict[str, int] = {}
   ends: dict[str, tuple[str, str]] = {".": (previous, "HEAD")}
   for sub, paths in FORMAT_PATHS.items():
      before, now = pinned(root, previous, sub), pinned(root, "HEAD", sub)
      ends[sub] = (before, now)
      for kinds, sha in ((old, before), (new, now)):
         for kind, v in newest_formats(root / sub, sha, paths).items():
            kinds[kind] = max(v, kinds.get(kind, v))
   migrations = load_migrations(root)
   for kind in sorted(new):
      if kind not in old:
         report.added[kind] = new[kind]
      elif new[kind] > old[kind]:
         report.raised[kind] = (old[kind], new[kind])
         report.missing += [f"{kind}/{v}" for v in migrations.missing_steps(kind, old[kind], new[kind])]
   report.dropped = {k: v for k, v in sorted(old.items()) if k not in new}
   for one in migrations.all_steps():
      if one.kind in report.raised and report.raised[one.kind][0] <= one.from_version < report.raised[one.kind][1]:
         report.steps.append(f"{one.kind}: {one.from_version} -> {one.to_version} ({one.summary})")
   before, now = ends[ENGINE]
   report.headers = git(root / ENGINE, "diff", "--name-status", before, now, "--", HEADERS).splitlines()
   for repo, (before, now) in ends.items():
      name = "umbrella" if repo == "." else repo
      count = int(git(root / repo, "rev-list", "--no-merges", "--count", f"{before}..{now}"))
      report.commits[name] = (count, web_page(root, repo))
   return report


def markdown(report: Report, version: str) -> str:
   """!The release notes' section.
   @param report   from compare()
   @param version  this release
   @return the text
   """
   if report.previous is None:
      return (f"## Changes since the previous release\n\n{version} is the first release: projects can be upgraded "
              f"from it to every later release.\n")
   out = [f"## Changes since {report.previous}", "", "### Project formats", ""]
   if not (report.raised or report.added or report.dropped):
      out += ["No format changed: games made with the previous release open as they are."]
   if report.raised or report.dropped:
      out += ["Games made with an earlier release are upgraded when the Studio opens them, or with "
              "`./migrate path/to/game` (the changed files are copied to the game's `upgrade-backups/` first).", ""]
   out += [f"- `{k}` {a} -> {b}" for k, (a, b) in report.raised.items()]
   out += [f"  - {line}" for line in report.steps]
   out += [f"- `{k}` {v}: new" for k, v in report.added.items()]
   out += [f"- `{k}` {v}: no longer read (files of this kind are left as they are)" for k, v in report.dropped.items()]
   out += ["", "### Engine headers (a game's own C++)", ""]
   out += [f"- {line.replace(TAB, ' ')}" for line in report.headers] or ["No header changed."]
   out += ["", "### Commits", ""]
   out += [f"- {repo}: [{count} commits]({page}/compare/{report.previous}...{version})"
           for repo, (count, page) in report.commits.items()]
   return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
   """!Command-line entry point; see the module docstring.
   @param argv  arguments without the program name, or None for sys.argv
   @return exit status
   """
   p = argparse.ArgumentParser(description="Changes since the previous release (D-41).")
   p.add_argument("--version", required=True, help="this release (YYYY.MM.DD.MMMM)")
   p.add_argument("--previous", help="the previous release tag (default: the newest before --version)")
   p.add_argument("--out", type=Path, help="write the section here instead of printing it")
   p.add_argument("--check-steps", action="store_true", help="fail when a raised format has no upgrade step")
   p.add_argument("--root", type=Path, default=Path("."), help="the umbrella checkout (default: here)")
   args = p.parse_args(argv)
   try:
      report = compare(args.root, args.version, args.previous)
   except HistoryError as e:
      print(f"error: {e}; run it in a full clone (git fetch --tags; git submodule update --init)", file=sys.stderr)
      return EXIT_NO_HISTORY
   text = markdown(report, args.version)
   if args.out:
      args.out.parent.mkdir(parents=True, exist_ok=True)
      args.out.write_text(text, encoding="utf-8")
   else:
      print(text, end="")
   if args.check_steps and report.missing:
      for missing in report.missing:
         print(f"::error::{missing} has no upgrade step to the next version (engine/tools/migrations/steps/): "
               f"a game made with {report.previous} could not be opened", file=sys.stderr)
      return EXIT_MISSING
   return 0


if __name__ == "__main__":
   sys.exit(main())
