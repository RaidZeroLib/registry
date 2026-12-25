# Publishing a package

Open a pull request adding one entry to [packages.toml](packages.toml) for each package your recipe produces.

```toml
[my-library]
git = "https://github.com/you/my-library.git"
recipe = "recipe"  # Folder containing recipe.yaml
# branch = "main"  # Optional
```

Use `[package.build]` to register specific builds of a shared package. This example registers `pros_<number>` builds.

```toml
[v5-platform-mutex.pros]
git = "https://github.com/RaidZeroLib/third-party.git"
recipe = "packages/pros"
```

## Publishing updates

After merge, the registry checks the branch hourly.

- For a new release, bump the recipe version. For a packaging fix, increment the build number.
- Stable versions go to the main channel. Prereleases such as `1.3.0b1` and `1.3.0rc1` go only to beta.
- Once a package has a beta, all its stable builds are copied to beta too. New ones may take until the next hourly run.
- A recipe can use beta dependencies only when all its outputs are prereleases.

## Trying prereleases

With Pixi 0.86 or newer, switch to the beta channel in `pixi.toml` and run `pixi update`.

```toml
[workspace]
channels = ["https://prefix.dev/ryan4253/raidzerolib-beta", "https://prefix.dev/conda-forge"]
```

Beta falls back to the main channel for other packages. To switch back, restore the main channel and run `pixi update`.
