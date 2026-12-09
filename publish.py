"""Builds the packages in packages.toml that the channel does not have yet and, with --upload, uploads them.

A repository may only publish the names registered to it, so it cannot replace another repository's packages.
"""

import argparse
import shutil
import subprocess
import sys
import tomllib
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

CHANNEL = "ryan4253/raidzerolib"
CHANNEL_URL = f"https://prefix.dev/{CHANNEL}"
SUBDIRS = ["noarch", "linux-64"]
CHECKOUTS = Path("checkouts")
OUTPUT = Path("output")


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
        if key not in sources:
            sources[key] = Source(*key)
        sources[key].recipes[name] = entry["recipe"]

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

    return 1 if failed else 0


def publish(source: Source, upload: bool) -> None:
    tag = latest_tag(source.git) if source.ref == "latest-tag" else None
    if source.ref == "latest-tag" and tag is None:
        print(f"{source.name} has no v* tag yet, nothing to publish")
        return
    ref = tag or source.ref

    checkout = CHECKOUTS / source.name
    output = OUTPUT / source.name
    subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--branch", ref, source.git, checkout], check=True)

    recipes = []
    for name, recipe in source.recipes.items():
        if (checkout / recipe / "recipe.yaml").exists():
            recipes += ["--recipe", checkout / recipe]
        else:
            print(f"::warning::{source.name} has no {recipe}/recipe.yaml at {ref} yet, skipping {name}", flush=True)
    
    if recipes:
        command = ["rattler-build", "build", "--output-dir", output, "--skip-existing", "all", *recipes]
        # The output folder holds the variants built now and the channel those skipped, so the solver needs both
        subprocess.run([*command, "-c", CHANNEL_URL, "-c", "conda-forge", "--channel-priority", "disabled"], check=True)

    packages = [package for subdir in SUBDIRS for package in sorted((output / subdir).glob("*.conda"))]
    for package in packages:
        name, version, _ = package.name.removesuffix(".conda").rsplit("-", 2)
        if name not in source.recipes:
            raise PublishError(f"built {name}, which is not registered to {source.name}")
        if tag is not None and tag != f"v{version}":
            raise PublishError(f"tag {tag} does not match {name} version {version}")

    if not packages:
        print("the channel has every package already")
    elif upload:
        command = ["rattler-build", "upload", "prefix", "--channel", CHANNEL, "--skip-existing", *packages]
        subprocess.run(command, check=True)
    else:
        print("would upload:", *(package.name for package in packages))


def latest_tag(url: str) -> str | None:
    command = ["git", "ls-remote", "--tags", "--refs", "--sort=-version:refname", url, "v*"]
    lines = subprocess.run(command, check=True, capture_output=True, text=True).stdout.splitlines()
    return lines[0].split("refs/tags/", 1)[1] if lines else None


if __name__ == "__main__":
    sys.exit(main())
