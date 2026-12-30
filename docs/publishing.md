# CI and releases

Tonable uses GitHub Actions in
[iamursky/tonable](https://github.com/iamursky/tonable/actions). CI validates source
changes; the Release workflow publishes the exact distributions it has tested.
No Live installation, client configuration or user library is changed by CI.

## Continuous integration

[ci.yml](https://github.com/iamursky/tonable/blob/main/.github/workflows/ci.yml)
runs on branch pushes, pull requests and manual dispatches. It also runs as a
reusable workflow for releases.

- Locked dependencies, Ruff lint and formatting on Python 3.13.
- Full tests on Linux and macOS, each with Python 3.11 and 3.13.
- A fresh sdist, then a wheel built from that sdist.
- Strict Twine metadata validation and archive composition checks, including
  production Remote Script resources and both MIT notice files.
- Full tests from the extracted sdist on Python 3.11, outside the checkout.
- Clean-environment wheel installation, entry points, temporary-library component
  installation/replacement/removal, `uvx` launch and discovery of 36 MCP tools.
- A `python-distributions` artifact retained for 30 days, uploaded only after all
  checks pass.

Tests use a fake Live API, temporary homes and loopback sockets. They do not prove
Live behavior, audio quality or Windows compatibility. Before a release, repeat
the [manual Live checklist](../tests/manual_checklist.md) in a disposable Set and
verify read-only connections in each intended client. Record the commit, Live,
client and OS versions with the results.

Third-party Actions are pinned to full commit SHAs; uv is pinned to 0.13.5. Normal
CI has a read-only repository token and no PyPI credentials. Keep pins current
through reviewed changes.

## Release a version

A release note in `main` is the command to release. Nobody pushes a tag by hand, and
no computer of the owner is needed.
[release-from-note.yml](https://github.com/iamursky/tonable/blob/main/.github/workflows/release-from-note.yml)
looks at each push to `main`. If `docs/releases/v<version>.md` exists for the version
in `pyproject.toml` and that tag does not exist, it runs the complete CI workflow,
puts the tag on that commit and starts
[release.yml](https://github.com/iamursky/tonable/blob/main/.github/workflows/release.yml)
on the tag. If a check fails, there is no tag and no release.

1. Collect the text for the next release in `docs/releases/next.md`. This draft never
   starts a release.
2. In one pull request, update the package version in `pyproject.toml` and
   `remote_script/Tonable/version.py`; refresh `uv.lock`. Update versioned links in the
   README and `docs/clients.md` (check with `grep -rn '<previous version>' README.md
   docs`). Copy the draft to `docs/releases/v<version>.md`, finish it there, and return
   `next.md` to its template.
3. Merge it into `main` when CI passes. The merge starts the release.
4. Release checks that the tag equals the package version and its commit is on
   `main`, then runs the complete CI workflow again.
5. The GitHub job downloads the tested wheel and sdist, calculates SHA-256 sums,
   and publishes a release with both files and `SHA256SUMS.txt`. It stages the
   release as a draft until its files are attached. Reruns compare existing
   assets and refuse to replace different bytes.
6. If `PYPI_PUBLISH_ENABLED` is exactly `true`, the PyPI job publishes those same
   wheel/sdist bytes using OIDC. It does not check out or build source. Only this
   job receives `id-token: write`; only the GitHub release job receives
   `contents: write`.
7. A final job compares PyPI's hashes with the tested artifacts, then launches
   `tonable==<version>` from the public registry in a clean temporary home and
   confirms discovery of all 36 tools. No registry-install claim relies only on
   a successful upload response.

`release.yml` is started explicitly because a tag made with `GITHUB_TOKEN` does not
start workflows by itself. It runs on the tag, not on `main`: PyPI trusts only
`release.yml` with the `pypi` environment, and that environment may accept only
version tags.

A new note for a version that already has a tag or is on PyPI fails the workflow, and
so does a note whose version differs from `pyproject.toml`. If the checks fail before
the tag, merge a fix: the next push to `main` tries again. If `release.yml` fails after
the tag, re-run only its failed jobs. If the package itself is wrong, issue a new version.

After a release, check the GitHub release, the PyPI page and
`uvx --python 3.11 --from 'tonable==<version>' tonable --version`, then tell the owner
what came out.

Do not move a published tag or replace release assets. Fix a released package by
issuing a new version. After a partial workflow failure, inspect what was already
published before retrying. PyPI version uploads are immutable; the workflow does
not silently skip existing files.

## Return to an earlier version

On a computer, install the earlier version, then replace the Remote Script, because
both parts must have the same version. For 0.9.0:

```sh
uv tool install --force --python 3.11 'tonable==0.9.0'
tonable install --replace
```

Restart Live and the MCP client. If a client starts Tonable through `uvx`, change the
version in its configuration too.

For everyone, publish a new version: revert the bad commits in `main`, raise the
version and add its note. For example, a broken 0.11.0 is followed by 0.11.1 with the
code of 0.10.0. Never delete or move the tag, and never delete the PyPI files: PyPI does
not accept the same version twice.

Until the new version is out, the owner can yank the broken one in the PyPI project
settings, so that installers skip it unless it is requested exactly. To show the
earlier release as the latest on GitHub, run
`gh release edit v0.10.0 --repo iamursky/tonable --latest`.

## Enable PyPI once

GitHub release downloads work independently of PyPI. The repository variable
`PYPI_PUBLISH_ENABLED` must stay `false` until the owner has configured the
publisher. The owner confirmed the pending publisher for Tonable on 6 November
2026; the repository variable is now enabled. No long-lived PyPI token is required.

Sign in to the intended PyPI owner account and open
[account publishing](https://pypi.org/manage/account/publishing/). If `tonable`
does not exist, add a pending GitHub publisher using these exact values:

| Field | Value |
|---|---|
| PyPI project name | `tonable` |
| GitHub owner | `iamursky` |
| GitHub repository | `tonable` |
| Workflow filename | `release.yml` |
| Environment | `pypi` |

For an existing project you own, configure the equivalent publisher in its
publishing settings. Use GitHub's `pypi` environment and restrict deployment refs
to version tags. Then enable the repository variable:

```sh
gh variable set PYPI_PUBLISH_ENABLED --repo iamursky/tonable --body true
gh workflow run release.yml --repo iamursky/tonable --ref v0.10.0
```

The dispatch reruns validation and verifies existing GitHub assets before the
first PyPI upload. Use it only after confirming ownership and the publisher
configuration. A pending publisher does not reserve the package name; PyPI may
reject an unavailable name. See the official
[pending-publisher guide](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
and [publishing workflow guide](https://docs.pypi.org/trusted-publishers/using-a-publisher/).

After upload, verify version 0.10.0 at
[PyPI](https://pypi.org/project/tonable/0.10.0/), compare its file hashes with the
GitHub release, and test the registry command from outside the checkout:

```sh
uvx --python 3.11 --from 'tonable==0.10.0' tonable --version
```

Only then advertise registry installation. Until then, use the versioned GitHub
wheel URL in the README and client examples.

## Local reproduction

```sh
uv sync --locked --python 3.13
uv lock --check
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv build
uvx --from twine==7.0.0 twine check --strict dist/*
uv run python scripts/check_sdist.py --python 3.11
uv run python scripts/check_distribution.py \
  --wheel dist/tonable-0.10.0-py3-none-any.whl \
  --sdist dist/tonable-0.10.0.tar.gz --python 3.11
```

Start with a fresh `dist/` containing only the candidate version. Build output is
ignored by Git; CI artifacts and published release files retain the reviewed
outputs. Preserve MIT, upstream notices and the existing author credits. Review
source and distribution contents for credentials and local runtime data before
publishing; never include `~/.tonable/session.json` or raw private reports.
