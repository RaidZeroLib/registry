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

Once merged, new versions are published within the hour:

- `ref = "latest-tag"`: each new `v*` tag, which must match the package version
- a branch: each version or build number not yet on the channel

You only need another pull request to add a package name, change where a package comes from, or remove one.
