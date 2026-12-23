"""Builds the packages in packages.toml that the channel does not have yet and, with --upload, uploads them.

A repository may only publish the names registered to it, so it cannot replace another repository's packages.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tomllib
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from packaging.version import InvalidVersion, Version

CHANNEL = "ryan4253/raidzerolib"
BETA_CHANNEL = "ryan4253/raidzerolib-beta"
SUBDIRS = ["noarch", "linux-64"]
CHECKOUTS = Path("checkouts")
OUTPUT = Path("output")


class PublishError(Exception):
    pass


@dataclass
class Source:
    """A repository branch and its registered packages."""

    git: str
    branch: str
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

    # Packages from the same repository and branch are built together since they can depend on one another.
    sources: dict[tuple[str, str], Source] = {}
    for name, entry in tomllib.loads(Path("packages.toml").read_text()).items():
        key = (entry["git"], entry.get("branch", "main"))
        sources.setdefault(key, Source(*key)).recipes[name] = entry["recipe"]

    for folder in (CHECKOUTS, OUTPUT):
        shutil.rmtree(folder, ignore_errors=True)

    failed = []
    for source in sources.values():
        print(f"::group::{source.name} at {source.branch}", flush=True)
        try:
            publish(source, args.upload)
        except (PublishError, InvalidVersion, subprocess.CalledProcessError) as error:
            print(f"::error::{source.name}: {error}", flush=True)
            failed.append(source.name)
        print("::endgroup::", flush=True)

    if failed:
        print(f"failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def publish(source: Source, upload: bool) -> None:
    checkout = CHECKOUTS / source.name / source.branch
    output = OUTPUT / source.name / source.branch
    subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--branch", source.branch, source.git, checkout], check=True)

    # Only opt into beta dependencies when every output of a recipe is a prerelease.
    stable, beta = [], []
    build = ["rattler-build", "build", "--output-dir", output]
    for recipe in dict.fromkeys(source.recipes.values()):
        path = checkout / recipe
        if not (path / "recipe.yaml").exists():
            print(f"::warning::{source.name} has no {recipe}/recipe.yaml at {source.branch} yet, skipping", flush=True)
            continue

        rendered = subprocess.check_output([*build, "--render-only", "--quiet", "--recipe", path])
        outputs = json.loads(rendered)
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
    for subdir in SUBDIRS:
        for package in sorted((output / subdir).glob("*.conda")):
            name, version, _ = package.stem.rsplit("-", 2)
            if name not in source.recipes:
                raise PublishError(f"built {name}, which is not registered to {source.name}")
            channel = BETA_CHANNEL if Version(version).is_prerelease else CHANNEL
            packages[channel].append(package)

    for channel, files in packages.items():
        if not files:
            continue
        if upload:
            command = ["rattler-build", "upload", "prefix", "--channel", channel, "--skip-existing", *files]
            subprocess.run(command, check=True)
        else:
            print(f"would upload to {channel}:", *(file.name for file in files))


if __name__ == "__main__":
    sys.exit(main())
