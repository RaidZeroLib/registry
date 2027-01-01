# RaidZeroLib registry

Every hour, the registry checks for new versions and builds of [registered packages](packages.toml).
Stable builds go to [main](https://prefix.dev/channels/@ryan4253/raidzerolib) and prereleases to
[beta](https://prefix.dev/channels/ryan4253/raidzerolib-beta).

[Register a package](CONTRIBUTING.md), or run `pixi run publish` to preview uploads locally.

Publishing runs on Linux x86-64 and ARM64, Apple Silicon and Windows x86-64.
Linux x86-64 also publishes shared `noarch` packages.
After each round, failed runners retry if any runner published new packages.
Publishing stops after five rounds or when a round makes no progress.
Pull requests run once without uploading.
