# 0034. Releases and update channels

- Status: accepted
- Date: 2026-12-11
- Decided by the maintainer on 2026-12-11
- Amends: [ADR-0033](0033-benchmark-and-release.md) section 5 ("Pinned installs") and section 6

## Context

An Agent Skill has no package registry: it is a folder in a git repository, and the `skills` CLI copies it from
there. What the CLI does with versions decides what a "release" means for users. From the CLI's documentation and
source (`skills` 1.10.1 from npm: its command reference and its source parser `parseSource`, read on 2026-12-11):

- `npx skills add mldll/is-it-really-real --skill is-it-really-real` installs the default branch (`main`) at its
  latest commit, and records the source and the commit.
- `npx skills update` installs the latest commit of the ref an install tracks. An install without a ref follows
  `main`, so every merged PR reaches its users at their next update, although the benchmark and the release checks
  cover only the end of a milestone.
- `owner/repo@<ref>` reads `<ref>` as a ref only when it looks like a version (`v0.1.0`) or a commit hash; any other
  word after `@` is a skill name. A branch is named with `#`: `owner/repo#<branch>`. An install pinned to a tag
  never changes on `update`.
- The skill's own version is `__version__` in `scripts/irr_common/__init__.py` (and `pyproject.toml`), which every
  output envelope records as `tool_version`. Before the first release it is `0.0.1`.

## Decision

1. **A `stable` branch is the update channel.** It points at the latest release tag and moves only when a release
   is made. The documented install command becomes
   `npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real`, so `npx skills update` brings
   released versions only. Development stays on `main` and is unchanged for contributors. A tag (`@v0.1.0`) stays
   documented for a fixed install; the plain command (no ref) is documented as following `main`, for testing
   unreleased work.
2. **Versions.** `v0.<minor>.<patch>`: one minor release per milestone, after its close (M7: `v0.1.0`; M8, claims
   mode: `v0.2.0`), and patch releases (`v0.1.1`) for fixes. When `1.0` comes is decided later.
3. **A release** (the maintainer; tags cannot be pushed from cloud sessions):
   1. the release checks of the milestone (full suite on Linux and the Windows suite) pass on the release commit;
   2. one release PR changes only the version (`__init__.py`, `pyproject.toml`, `uv.lock`) to the release's
      number; it needs no new release checks, since it changes no behaviour (the maintainer confirms that the
      recorded checks hold);
   3. the tag `v<version>` on that PR's commit of `main`, checked to equal `__version__`;
   4. `stable` moved to the tag (`git push origin v<version>^{commit}:refs/heads/stable`);
   5. a GitHub release with notes (what changed for users, the install command, known limits); no
      `CHANGELOG.md` for now;
   6. a check from a fresh shell that both `#stable` and `@v<version>` install that version, and, from the second
      release on, that `npx skills check` on an install of the previous release from `#stable` reports the update.
4. **A fix between releases.** If `main` holds no unreleased change in `skills/is-it-really-real/` other than the
   fix, the patch release is made from `main` as in 3. Otherwise the fix waits for the next release, or, with the
   maintainer's approval, a branch `release/0.<minor>` is cut from the tag, the fix is merged there, and the patch
   is tagged and released from it. `stable` then moves to that tag; moving it back to `main`'s line at the next
   minor release is a forced update, which only the maintainer makes.
5. **`stable` is protected** like `main`: no deletion, and only the maintainer moves it (a ruleset with the
   maintainer as bypass actor).
6. **The first release (M7-04)** follows 3, with the version PR from `0.0.1` to `0.1.0` as a fourth exception to
   ADR-0033 section 6 (no re-run of the M7 release checks; the maintainer confirms them). The documentation of the
   channel (`README.md`'s install command, `docs/INSTALL.md` sections 2 and 7, and the tests that read them) changes
   in M7-04's change after the tag, which ADR-0033 section 6 already allows, once `stable` exists and the install
   check of 3.6 has passed.

## Consequences

- Users who install with the documented command get only released, checked versions, and `npx skills update` keeps
  them on the latest release. Reports name the version that wrote them.
- Each release takes a few more maintainer steps (the version PR, moving `stable`, the install check).
- A fix reaches `stable` users only through a release.
- The `#` form must be quoted in some shells (it is in the documented command).
- Users of the plain command follow `main` and get unreleased work; the docs say so.

## Alternatives considered

- **Rolling `main`, tags as checkpoints:** the simplest, but `npx skills update` would bring every merged change,
  validated only at the milestone's end.
- **Tags only (`@vX.Y.Z` everywhere):** fully reproducible, but `npx skills update` never brings anything new, and
  users must find each new tag themselves.
- **A release branch as the default branch:** the plain command would install releases, but every contributor's PR
  would target a branch that is not the default, against GitHub's defaults and the existing tooling.
- **Tagging `v0.1.0` with the code still at `0.0.1`:** every report would name the wrong version.

### Amendment (2026-12-14, M8-01): claims mode is milestone M9

The maintainer moved claims mode from milestone M8 to M9 on 2026-12-11. M8 is now the open judgement mode (ADR-0035)
and M10 the optional MCP server. The example of section 2 reads "M7: `v0.1.0`; M8: `v0.2.0`": one minor release per
milestone, whatever the milestone holds. The decision is otherwise unchanged. (Since 2026-12-24 the optional MCP
server is M12: M10 holds fixes after claims mode and M11 extends it.)
