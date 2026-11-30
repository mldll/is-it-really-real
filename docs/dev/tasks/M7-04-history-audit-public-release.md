# M7-04: [MAINTAINER] Audit the full history, make the repository public, release v0.1.0

- Status: ready
- Tags: [MAINTAINER]
- Depends on: M7-99 (runs on a clean tree after the close)
- Read first: `docs/decisions/0033-benchmark-and-release.md` (section 6), `docs/dev/WORKFLOW.md` ("Checks", CI
  modes), `docs/decisions/0024-ci-modes-and-local-gate.md`, `cases/README.md` ("Rules"),
  `docs/dev/validation/README.md` ("Local test media")

## Goal

The repository becomes public with nothing in its history that should not be there, CI switches to public mode,
and `v0.1.0` is tagged with release notes. Claude prepares the audit commands and the release notes, and reads the
audit's output where the maintainer asks; the maintainer runs everything that touches the remote, visibility,
tags and history.

## Deliverables (the runbook `docs/dev/validation/M7-04-*.md`, written when the task is taken)

1. **Audit (AI runs on a local clone, Maintainer reviews).** Every check covers every commit of every branch
   (`git rev-list --all`):
   - secrets: `gitleaks detect --log-opts="--all"` or an equivalent pinned tool, plus a grep for the key names
     `IRR_*_API_KEY` with values;
   - personal data: the maintainer's e-mail and name outside the git author fields; coordinates, dated file names
     or names of people in fixtures and docs;
   - media: every image, video or PDF blob ever committed, listed with its path and first commit and checked
     against a recorded licence (`cases/README.md`, `tests/fixtures/` READMEs);
   - large blobs (over 1 MiB);
   - files under `validation-media/`, `irr-runs/` or `.irr-cache/` in any commit.

   A finding is fixed in a normal PR when it is only in the tree. When it is in history, the runbook gives the
   `git filter-repo` commands, the backup and the force-push. That step is the maintainer's, and it needs every
   contributor to re-clone, so the runbook says so.
2. **Settings (Maintainer).**
   - The repository variable `CI_MODE` set to `public`.
   - Visibility set to public.
   - Branch protection kept, including squash-only merging and deleted head branches.
   - A check that the first public CI run on `main` passes.
3. **Release (Maintainer; AI drafts the notes).**
   - The tag `v0.1.0` on the close's commit of `main` (cloud sessions cannot push tags).
   - A GitHub release with notes covering what it does, the install command, the benchmark headline with a link,
     the limitations link, and that it is a first release.
   - `README.md`'s status line changed in a small PR, the only change after the tag, plus badges that need public
     visibility.
4. **After the release (AI checks).** `npx skills add mldll/is-it-really-real@v0.1.0 --skill is-it-really-real
   --list` resolves from a fresh shell. Any listing on skills.sh is observed and recorded, never requested.

## Acceptance criteria

1. The audit's result table lists each check, its tool and version, and its finding count, with every finding
   resolved.
2. The repository is public, `CI_MODE` is `public`, and the first public CI run is green.
3. `v0.1.0` exists on the close's commit with release notes; the install command with `@v0.1.0` works.

## Out of scope

- Any code change (a finding that needs one becomes a `fix/` PR before the tag).
- Listing on registries or announcing the release.

## Decisions

## Outcome

## Follow-ups
