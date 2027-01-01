"""Builds the packages in packages.toml that the channel does not have yet and, with --upload, uploads them.

A repository branch may only publish its registered package names and build identifiers.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tomllib
import urllib.parse
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path

from packaging.version import InvalidVersion, Version

CHANNEL = "ryan4253/raidzerolib"
BETA_CHANNEL = "ryan4253/raidzerolib-beta"
NOARCH_BUILD_PLATFORM = "linux-64"
CHECKOUTS = Path("checkouts")
OUTPUT = Path("output")


class PublishError(Exception):
    pass


@dataclass
class Source:
    """A repository branch and its registered packages."""

    git: str
    branch: str
    recipes: list[str] = field(default_factory=list)
    builds: set[tuple[str, str | None]] = field(default_factory=set)

    def check_build(self, name: str, build: str) -> None:
        if (name, None) in self.builds:
            return
        identifier, _, number = build.rpartition("_")
        if not identifier or not number.isdecimal() or (name, identifier) not in self.builds:
            raise PublishError(f"{name} build {build} is not registered to {self.name} at {self.branch}")

    @property
    def name(self) -> str:
        """The URL without scheme and .git, such as github.com/RaidZeroLib/platform."""
        url = urllib.parse.urlsplit(self.git)
        return (url.netloc + url.path).removesuffix(".git").strip("/")


def load_sources(path: Path) -> list[Source]:
    # Build each branch together so its recipes can depend on one another.
    sources: dict[tuple[str, str], Source] = {}
    for name, package in tomllib.loads(path.read_text()).items():
        if not isinstance(package, dict) or not package:
            raise PublishError(f"expected [{name}] or [{name}.build] in {path}")
        entries = {None: package} if isinstance(package.get("git"), str) else package
        for identifier, entry in entries.items():
            if (not isinstance(entry, dict) or not {"git", "recipe"} <= entry.keys() <= {"git", "recipe", "branch"}
                    or not all(isinstance(value, str) for value in entry.values())):
                raise PublishError(f"invalid registration for {name} in {path}")
            key = (entry["git"], entry.get("branch", "main"))
            source = sources.setdefault(key, Source(*key))
            if entry["recipe"] not in source.recipes:
                source.recipes.append(entry["recipe"])
            source.builds.add((name, identifier))
    return list(sources.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true", help="upload the built packages to the channel")
    args = parser.parse_args()

    try:
        sources = load_sources(Path("packages.toml"))
    except PublishError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1

    for folder in (CHECKOUTS, OUTPUT):
        shutil.rmtree(folder, ignore_errors=True)

    platform = json.loads(subprocess.check_output(["pixi", "info", "--json"]))["platform"]
    subdirs = [platform]
    if platform == NOARCH_BUILD_PLATFORM:
        subdirs.append("noarch")

    failed = []
    for source in sources:
        print(f"::group::{source.name} at {source.branch}", flush=True)
        try:
            publish(source, subdirs, args.upload)
        except (PublishError, InvalidVersion, subprocess.CalledProcessError) as error:
            print(f"::error::{source.name}: {error}", flush=True)
            failed.append(source.name)
        print("::endgroup::", flush=True)

    sync_beta(subdirs, args.upload)

    if failed:
        print(f"failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def publish(source: Source, subdirs: list[str], upload: bool) -> None:
    checkout = CHECKOUTS / source.name / source.branch
    output = OUTPUT / source.name / source.branch
    subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--branch", source.branch, source.git, checkout], check=True)

    # Only opt into beta dependencies when every output of a recipe is a prerelease.
    stable, beta = [], []
    build = ["rattler-build", "build", "--output-dir", output, "--noarch-build-platform", NOARCH_BUILD_PLATFORM]
    for recipe in source.recipes:
        path = checkout / recipe
        if not (path / "recipe.yaml").exists():
            print(f"::warning::{source.name} has no {recipe}/recipe.yaml at {source.branch} yet, skipping", flush=True)
            continue

        rendered = subprocess.check_output([*build, "--render-only", "--quiet", "--recipe", path])
        outputs = json.loads(rendered)
        for item in outputs:
            rendered_recipe = item["recipe"]
            source.check_build(rendered_recipe["package"]["name"], rendered_recipe["build"]["string"])
        if outputs:
            prerelease = all(Version(item["recipe"]["package"]["version"]).is_prerelease for item in outputs)
            recipes = beta if prerelease else stable
            recipes.extend(["--recipe", path])

    channels = ["-c", f"https://prefix.dev/{CHANNEL}", "-c", "conda-forge", "--channel-priority", "disabled"]
    if stable:
        subprocess.run([*build, "--skip-existing", "all", *stable, *channels], check=True)
    if beta:
        subprocess.run([*build, "--skip-existing", "all", *beta, "-c", f"https://prefix.dev/{BETA_CHANNEL}",
                        *channels], check=True)

    packages = {CHANNEL: [], BETA_CHANNEL: []}
    for subdir in subdirs:
        for package in sorted((output / subdir).glob("*.conda")):
            name, version, build_string = package.stem.rsplit("-", 2)
            source.check_build(name, build_string)
            channel = BETA_CHANNEL if Version(version).is_prerelease else CHANNEL
            packages[channel].append(package)

    for channel, files in packages.items():
        send(channel, files, upload)


def sync_beta(subdirs: list[str], upload: bool) -> None:
    """Copy main's builds of every package that has a beta.

    Pixi only considers the first channel that has a package, so a beta would otherwise hide all its stable builds.
    """
    beta = list_builds(BETA_CHANNEL)
    names = {build["name"] for build in beta}
    existing = {(build["subdir"], build["fn"]) for build in beta}

    files = []
    for build in list_builds(CHANNEL):
        if build["subdir"] not in subdirs:
            continue
        if build["name"] in names and (build["subdir"], build["fn"]) not in existing:
            path = OUTPUT / "beta" / build["subdir"] / build["fn"]
            subprocess.run(["curl", "-fsSL", "--create-dirs", "-o", path, build["url"]], check=True)
            files.append(path)
    send(BETA_CHANNEL, files, upload)


def list_builds(channel: str) -> list[dict]:
    """List every build in a channel such as "ryan4253/raidzerolib", leaving out the channels it falls back to.

    Each build is a repodata record from Pixi. The fields used here are:
        name:   package name, such as "pros"
        fn:     file name, such as "pros-4.2.3-h4616a5c_2.conda"
        subdir: platform folder, such as "noarch"
        url:    download link
    """
    url = f"https://prefix.dev/{channel}"
    by_platform = json.loads(subprocess.check_output(["pixi", "search", "*", "--channel", url, "--json"]))
    builds = chain.from_iterable(by_platform.values())
    # Pixi also returns builds from the channels this one falls back to, so keep only its own.
    return [build for build in builds if build["url"].startswith(f"{url}/")]


def send(channel: str, files: list[Path], upload: bool) -> None:
    if not files:
        return
    if not upload:
        print(f"would upload to {channel}:", *(file.name for file in files))
        return

    # A successful --skip-existing invocation alone doesn't imply progress.
    existing = {(build["subdir"], build["fn"]) for build in list_builds(channel)}
    pending = [file for file in files if (file.parent.name, file.name) not in existing]
    if not pending:
        return
    subprocess.run(["rattler-build", "upload", "prefix", "--channel", channel, "--skip-existing", *pending], check=True)
    if output := os.getenv("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            print("published=true", file=stream)


if __name__ == "__main__":
    sys.exit(main())
