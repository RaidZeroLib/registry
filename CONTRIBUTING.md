# Publishing a package

Open a pull request adding your package to `packages.toml`:

```toml
[my-library]
git = "https://github.com/you/my-library.git"
recipe = "recipe"      # folder with recipe.yaml
ref = "latest-tag"     # or a branch, such as "main"
```

The pull request builds your package without uploading it. A maintainer checks that you own the repository, that the
name isn't another project's, and that the repository has a license.

After merge, the registry checks for updates hourly.

- With `ref = "latest-tag"`, the latest release goes to both channels. Beta also gets the latest prerelease
  if it is newer than the release or no release exists yet. Tags must match the package version with a leading
  `v` (e.g. `v1.2.0`, `v1.3.0a1`, `v1.3.0b2`, `v1.3.0rc1`).
- With a branch such as `ref = "main"`, each new version or build goes to the main channel.

Open another pull request only to add, remove, or change a package registration.

## Trying prereleases

With Pixi 0.86 or newer, replace the main channel with the [beta channel](https://prefix.dev/channels/ryan4253/raidzerolib-beta)
in `pixi.toml` and run `pixi update`.

```toml
[workspace]
channels = ["https://prefix.dev/ryan4253/raidzerolib-beta", "https://prefix.dev/conda-forge"]
```

Beta falls back to the main channel for other packages. To switch back, restore the main channel and run `pixi update`.
