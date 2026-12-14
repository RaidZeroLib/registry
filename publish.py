"""Builds the packages in packages.toml that the channel does not have yet and, with --upload, uploads them.

A repository may only publish the names registered to it, so it cannot replace another repository's packages.
"""

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from packaging.version import Version

CHANNEL = "ryan4253/raidzerolib"
BETA_CHANNEL = "ryan4253/raidzerolib-beta"
SUBDIRS = ["noarch", "linux-64"]
CHECKOUTS = Path("checkouts")
OUTPUT = Path("output")
TAG = re.compile(r"v\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?")


class PublishError(Exception):
    pass


@dataclass
class Source:
    """A git repository at a branch or "latest-tag", and the packages registered to it."""

    git: str
    ref: str
    recipes: dict[str, str] = field(default_factory=dict)  # package name -> recipe folder

    @property
    def name(self) -> str:
        """The URL without scheme and .git, such as github.com/RaidZeroLib/platform."""
        url = urllib.parse.urlsplit(self.git)
        return (url.netloc + url.path).removesuffix(".git").strip("/")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true", help="upload the built packages to the channel")
    args = parser.parse_args()

    # Packages from the same repository and ref are built together since they can depend on one another.
    sources: dict[tuple[str, str], Source] = {}
    for name, entry in tomllib.loads(Path("packages.toml").read_text()).items():
        key = (entry["git"], entry["ref"])
        sources.setdefault(key, Source(*key)).recipes[name] = entry["recipe"]

    for folder in (CHECKOUTS, OUTPUT):
        shutil.rmtree(folder, ignore_errors=True)

    failed = []
    for source in sources.values():
        print(f"::group::{source.name} at {source.ref}", flush=True)
        try:
            publish(source, args.upload)
        except (PublishError, subprocess.CalledProcessError) as error:
            print(f"::error::{source.name}: {error}", flush=True)
            failed.append(source.name)
        print("::endgroup::", flush=True)

    if failed:
        print(f"failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def latest_tags(url: str) -> list[str]:
    """Select the latest release and any newer prerelease, preserving the exact Git tag spelling."""
    command = ["git", "ls-remote", "--tags", "--refs", url, "v*"]
    lines = subprocess.run(command, check=True, capture_output=True, text=True).stdout.splitlines()
    tags = [line.split("refs/tags/", 1)[1] for line in lines]
    ordered = sorted(filter(TAG.fullmatch, tags), key=Version, reverse=True)
    release = next((tag for tag in ordered if not Version(tag).is_prerelease), None)
    selected = [release] if release else []
    if ordered and ordered[0] != release:
        selected.append(ordered[0])
    return selected


def publish(source: Source, upload: bool) -> None:
    tagged = source.ref == "latest-tag"
    refs = latest_tags(source.git) if tagged else [source.ref]
    if not refs:
        print(f"{source.name} has no supported version tag yet, nothing to publish")

    for ref in refs:
        prerelease = tagged and Version(ref).is_prerelease
        destinations = [BETA_CHANNEL] if tagged else []
        if not prerelease:
            destinations.append(CHANNEL)
        print(f"{source.name} at {ref}, for {', '.join(destinations)}", flush=True)
        checkout = CHECKOUTS / source.name / ref
        output = OUTPUT / source.name / ref
        subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--branch", ref, source.git, checkout], check=True)

        recipes = []
        for recipe in dict.fromkeys(source.recipes.values()):
            if (checkout / recipe / "recipe.yaml").exists():
                recipes += ["--recipe", checkout / recipe]
            else:
                print(f"::warning::{source.name} has no {recipe}/recipe.yaml at {ref} yet, skipping", flush=True)

        if not recipes:
            continue

        command = ["rattler-build", "build", "--output-dir", output, "--skip-existing", "all", *recipes]
        if prerelease:
            command.extend(["-c", f"https://prefix.dev/{BETA_CHANNEL}"])
        command.extend(["-c", f"https://prefix.dev/{CHANNEL}", "-c", "conda-forge", "--channel-priority", "disabled"])
        subprocess.run(command, check=True)

        packages = sorted(path for subdir in SUBDIRS for path in (output / subdir).glob("*.conda"))
        for package in packages:
            name, version, _ = package.name.removesuffix(".conda").rsplit("-", 2)
            if name not in source.recipes:
                raise PublishError(f"built {name}, which is not registered to {source.name}")
            if tagged and ref != f"v{version}":
                raise PublishError(f"tag {ref} does not match {name} version {version}")

        if not packages:
            print("the channel has every package already")
        elif upload:
            for channel in destinations:
                command = ["rattler-build", "upload", "prefix", "--channel", channel, "--skip-existing", *packages]
                subprocess.run(command, check=True)
        else:
            print("would upload:", *(package.name for package in packages))


if __name__ == "__main__":
    sys.exit(main())
