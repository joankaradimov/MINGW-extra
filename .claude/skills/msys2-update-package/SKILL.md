---
name: msys2-update-package
description: Update packages already committed in the MINGW-extra repo to newer upstream releases — finding what is out of date with the bundled check-updates.py, choosing the target version (semver majors and 0.x minors held unless the package is an application), moving pkgver, commit pins and the pins that follow a release, carrying the existing patches across with refresh-patches.py (keep, refresh or retire each one), rebuilding every environment and handing over drafted commit messages. Use whenever the user asks what is outdated, wants packages updated, bumped or upgraded, mentions a new upstream release of something this repo packages, or when patches stop applying after a version change, even if the request only names the package.
---

# Updating packages

A package in this repo is already built, verified and published; an update has to keep all of
that true at a new version. The `pkgver` line is the least of it. The work is choosing which
version, finding the pins that move with it, and carrying the patches across without letting
them rot. Nothing here commits: the result is edited recipes and drafted commit messages for
the maintainer.

Two scripts do the mechanical parts. Run them from the top of the checkout in an MSYS2 shell,
with `-I`, because they handle data fetched from upstream:

```bash
python -I .claude/skills/msys2-update-package/check-updates.py [PKG...]   # what is out of date
python -I .claude/skills/msys2-update-package/refresh-patches.py ...      # carry the patches
```

Every `makepkg-mingw` command below also takes `SRCDEST=<downloads dir outside the checkout>`;
without it the tarballs land beside the PKGBUILD.

## Phase 0 — what is out of date

```bash
python -I .claude/skills/msys2-update-package/check-updates.py --json <scratch>/updates.json
```

It reads every `*/PKGBUILD` committed at HEAD (a recipe being edited in the working tree is
checked as committed), takes its first remote source and fetches upstream's index of versions:

| The source is… | The index is… |
|---|---|
| on GitHub, or any `git+` or `git://` URL | the tags, by `git ls-remote` (GitHub over SSH) |
| a PyPI sdist | PyPI's release list; yanked releases are never a target |
| on SourceForge | the project's RSS feed |
| any other tarball | the directory listing beside it, and when a folder in its URL is named after the version, the folders next to that one (shown with a trailing `/`) |
| a pinned commit | upstream's HEAD, ordered by GitHub's compare API |

The current version is the index entry the source URL names, in upstream's own spelling, so no
mapping from `pkgver` is needed. Every other entry is compared with it: same text between the
numbers means the numbers decide (older is dropped, newer is considered); different text means
only the leading number can say, and a higher one is *undetermined*; a different name before
the first digit is another product and is ignored. A number with a date in it
(`2.0.20260917`) only compares with another dated one, so snapshots are undetermined too. When
upstream withdrew the current release itself (a yanked PyPI release), the result says so with
upstream's reason, and is never `current`.

| Status | Meaning | Next |
|---|---|---|
| `UPDATE` | a newer release in the current major, or upstream's HEAD descends from the pinned commit | Phase 1 |
| `MAJOR` | the only newer releases are in a later major | Phase 1, the major rule |
| `REVIEW` | only undetermined entries, a pin upstream's HEAD does not descend from, or a withdrawn current release with nothing newer | judge it in the session |
| `ERROR` | the index could not be fetched, or it lacks the current version | look by hand |

`also pinned:` lists the recipe's `_variables` that its other sources use: a submodule commit,
a bundled jar, a test framework. They move with the new release (Phase 3).

**The checker has no per-package rules, and must not grow any.** When it misreads a package,
make the generic rule better or judge the case in the session; a table of exceptions only
repeats what the PKGBUILD comments already say, and drifts. So expect some packages to show
the same `UPDATE` every run and be settled by reading their recipe: a package pinned to another
package's choice of version, a project whose update releases live in another repository.

Its blind spots, which only a person reading upstream catches:

- A renamed tag scheme (`v1.2` → `release-1.3`) reads as another product: the package looks
  current.
- A post-release (`0.16-p2` after `0.16`) counts as older; a pre-release (`4.37.0-rc1`) as
  undetermined.
- Update releases published in a separate repository are invisible; the next feature release's
  pre-release tags show up instead.
- A version that is a single number (`v250`) makes every release a new major.
- A version folder (`1.3/`) can exist before its release, holding only pre-releases: look
  inside before taking it as the target.
- Commit pins go through GitHub's unauthenticated API: 60 requests an hour.

## Phase 1 — choose the target

**Within the current major, take the newest release.** Never a pre-release (alpha, beta, rc,
`b1`, early access, snapshot) unless the user asks for one.

**A new major is held, unless the package is an application.** A major is a change in the
first number, or in the first two when the version starts with 0: `0.10` → `0.11` is a major.
Dates and build numbers (a first number of 1000 or more) have no majors. The number decides,
not the release notes: a minor release that lists breaking changes is still a minor and goes
through.

A held major is listed for the maintainer, never applied. Applications are the exception,
because a major only changes things for the person using the program. Telling what is an
application cannot be automated: read what the package installs and what in the repo depends
on it, decide, and give the reason when proposing the major.

| The package is… | Its major… | Because |
|---|---|---|
| a compiler, assembler, interpreter, runtime or build tool | is held | code built with it breaks |
| a console utility | is held | scripts call it |
| a library, Python module or header-only code | is held | its consumers break |
| a game | goes through | nothing is built on it |
| a GUI program | goes through, unless it loads plugins built against it | plugins break with its API |

A recipe that is several of these is held by its most breakable part: a GUI program that ships a
console utility beside it is held like the utility.

**A package pinned to another follows that one.** When the recipe's comments say its version
comes from another package (a library pinned to the release another project uses, bindings
built from an application's own tag), the target is whatever the parent's new release names, not
upstream's newest tag. Update parent and child together.

**`REVIEW` items:**

- Pre-releases only: nothing to do.
- A pinned commit that upstream's HEAD does not descend from: upstream rewrote its history. Read
  its log. If the new HEAD is a release (its tag or title names a version), take it and say the
  old commit is gone; otherwise ask.
- An undetermined entry that may be a real release under a new tag scheme: read upstream's
  release page and decide.
- A withdrawn current release (under `UPDATE` when something newer exists): read the reason.
  A newer release in the same major is the fix
  and goes first in the batch, whatever else is waiting; with none, ask, because going back to
  the release before is a downgrade and needs an `epoch`.

**Order.** Update a dependency before the packages that depend on it, and a parent together
with the packages pinned to it. Leave a package alone while the dependency update it needs is
held. A dependent only builds against the new release once it is installed: when the
dependency passes its isolated test, `pacman -U` it into the real root, the one install the
skills allow (`msys2-dependencies`).

**A package that builds itself.** A recipe with its own package in `makedepends`, such as a
compiler or assembler written in its own language, is built by the release already published:
CI installs that one and ignores the self-dependency when ordering builds. So the target has to
be a release the published one can build. Find out first, by building the target with the
installed package. When the new sources need something the old tool lacks (a header that
refuses older versions, a new directive, a macro it cannot expand), the update goes through the
releases in between, each built by the one before it:

- Find the newest release the current one builds. The sources' version checks and the release
  notes point at it, and a build settles it. Repeat from there, in as few steps as the builds
  allow.
- When no release gets past a wall, a bridge patch in that one step does by hand what the old
  tool cannot, such as replacing a macro with the values it computes. Its `Upstream:` line says
  it only exists to build that step with the previous one, and the next step drops it. Prove it
  changes nothing: the step built with and without it gives identical output.
- Each step is a full update (Phases 2 to 5): its own `pkgver`, `pkgrel=1` and patches, and its
  own branch when the patches live on one. Install each step before building the next, since
  that is what CI will have. Its `check()` should show the bootstrap still reaching a fixed
  point (the built tool rebuilds itself identically). Whatever other packages here build with
  it should come out the same as with the step before.
- Save each step's recipe and patches outside the checkout and leave the target in the working
  tree; the maintainer commits the steps in order.
- CI builds the recipe at the pushed HEAD with whatever is published, so the steps go out one
  push at a time, each once the repository's database lists the one before. Pushed together,
  they skip to the target, built by the old release.
- Once a step is published, compare it with the local build: its `.BUILDINFO` names the package
  that built it, and the binaries should differ only in timestamps, checksums and toolchain
  version strings.

The recipe's comment says that it builds with itself, and how to start the chain over without a
published package, for example from a prebuilt binary in the source tarball.

**Stop and ask before editing** when the target is a held major or the application call is
close; when the new release bundles a new library, changes its license, or drops Windows or
GNU-toolchain support; when the recipe needs a rewrite rather than a bump (a new build system, a
split into several packages); or when `msys2/MINGW-packages` now ships the package, in which
case propose dropping ours (`msys2-new-package`, Phase 0a).

## Phase 2 — read before editing

- The PKGBUILD's comments and every patch header: what each patch fixes, where it came from,
  its `Upstream:` link.
- Upstream's release notes between the two versions.
- The diff of upstream's build files between the two tags: `CMakeLists.txt` and `cmake/`,
  `meson.build`, `configure.ac`, `Cargo.lock`, `package.json` and its lockfile, Gradle and Maven
  files, `.gitmodules`. New dependencies, raised minimum versions, removed options the recipe
  still passes, configure-time downloads, newly bundled code and renamed DLLs show up here
  first. A blobless bare clone in a scratch directory is enough:
  ```bash
  git clone -q --bare --filter=blob:none git@github.com:<owner>/<repo>.git <scratch>/<repo>.git
  git -C <scratch>/<repo>.git diff --stat <old-tag> <new-tag> -- CMakeLists.txt cmake .gitmodules
  ```
- For a C++ library, its public headers between the two tags: Phase 5 needs to know whether
  the ABI changed.
- Whatever the patch headers or the recipe's comments say to re-check on a bump, such as the
  state of an upstream pull request a patch carries.
- `.claude/skills/msys2-new-package/survey.sh` on the new source tree: a release can start
  bundling a library MSYS2 packages.
- Arch's recipe at the new version, if there is one, for new dependencies and dropped flags.

## Phase 3 — move the recipe

- `pkgver` to the new version, `pkgrel=1`.
- A commit pin: the new hash, and `pkgver=r<count>.<short hash>` where the count is the old
  count plus the checker's "N commits ahead" (`git rev-list --count` counts every ancestor, so it
  grows by exactly the commits in between). A git source with a `pkgver()` function still gets
  its `pkgver` set by hand: CI builds with `--holdver`.
- Every `also pinned` variable, from the new release's own files, wherever the recipe's
  comment says it comes from: a `FetchContent` line, a submodule (`git -C <bare clone> ls-tree
  <new-tag> <path>`), a lockfile, a CI configuration.
- A minimum version upstream raised for a dependency this repo packages: raise the floor in
  `makedepends` or `depends` (`<dep>>=<version>`), because `--syncdeps` leaves an older
  installed release in place.
- `updpkgsums`, then `.claude/skills/msys2-pkgbuild/lint.sh <pkg>`.

## Phase 4 — carry the patches across

### Do they still apply?

`-o` downloads, extracts and runs `prepare()` without building:

```bash
(cd <pkg> && MINGW_ARCH=ucrt64 makepkg-mingw -o --cleanbuild) 2>&1 | tee <scratch>/prepare.log
```

| GNU patch said | The patch |
|---|---|
| nothing, or `succeeded at N (offset M lines)` | stays as it is |
| `succeeded at N with fuzz F` | needs a refresh: a hunk matched loosely, perhaps in the wrong place |
| `FAILED`, `saving rejects` | needs a refresh |
| `Reversed (or previously applied) patch detected` | is probably upstream's now: confirm, then retire |

If every patch stays, this phase is done. Otherwise refresh the whole series at once with
`refresh-patches.py`, rather than hunk by hunk with `patch --merge`. It commits the patches on
the old release in a throwaway repository and rebases them onto the new release, a three-way
merge with the old release as the base: code upstream moved still applies, a change upstream
already made comes out empty, and only real conflicts stop.

### Refreshing

It needs both trees unpatched. Extracting checks dependencies as a build would; if it stops on
one that is not installed, add `--nodeps`, which is safe here and only here, because nothing is
built:

```bash
T=<scratch>/<pkg>                    # outside the checkout and the package directory
mkdir -p $T/old && git archive HEAD <pkg> | tar -x -C $T/old
(cd $T/old/<pkg> && MINGW_ARCH=ucrt64 makepkg-mingw -o --noprepare)              # old tree
(cd <pkg> && MINGW_ARCH=ucrt64 makepkg-mingw -o --noprepare --cleanbuild)          # new tree

R=.claude/skills/msys2-update-package/refresh-patches.py
python -I $R start --work $T/queue --old $T/old/<pkg>/src/<dir> --new <pkg>/src/<dir> \
    <pkg>/0001-….patch <pkg>/0002-….patch …          # in prepare()'s order
```

A recipe that unpacks its own sources in `prepare()` (`noextract`) gets no tree from
`--noprepare`; unpack both tarballs the way its `prepare()` does, with the same options. The
same goes for anything `prepare()` does to the sources before its patches, such as converting a
file's encoding or generating one: do it to both trees, or a patch made in the queue will not
match what `prepare()` patches.
`<dir>` is where `prepare()` applies the patches; they are taken at `-p1` (`--strip 0` for
`-p0`). If `start` says a patch does not apply to the old tree, the recipe applies it some
other way (another directory, a condition): handle that one by hand.

A conflict stops the rebase and names the patch and the files. Resolve it by understanding
upstream's change and putting the patch's intent on top of it, `git add` the files, then
`python -I $R continue --work $T/queue`. When upstream fixed the same problem its own way, use
`skip` instead. Repeat until the rebase is through, then:

```bash
python -I $R finish --work $T/queue --version <new> <the same patches, same order>
```

It prints one verdict per patch, rewrites the files that need it, and verifies that the
patches, applied in order to the new tree, reproduce the rebased tree exactly.

| Verdict | What it did | What you do |
|---|---|---|
| `keep` | nothing: the file applies as it is | nothing |
| `refresh` | rewrote the diff from the rebased commit; kept the header, replaced any older `Refreshed for` line with `Refreshed for <new>.` | read the new hunks; if a resolved conflict changed what the patch does, say so in its header |
| `retire` | nothing: no change of the patch's is left | confirm upstream has the fix (changelog, the `Upstream:` link), since upstream may instead have deleted the code the patch touched; then delete the file and remove it from `source=()` and `prepare()` |

Kept patches keep their numbers, a retired one leaves a gap, a new one takes the next free
number. Then `updpkgsums` and the `-o --cleanbuild` run again: `prepare()` must report no fuzz.

### A clean rebase is not a working build

git merges text, not meaning. Code new in this release can call what a patch took away, and
nothing conflicts: a new function that uses a member the patches remove on Windows, or a
rewritten one that still calls an API the patched code no longer provides. So build every
environment before calling the patches done. While resolving a patch's conflict, carry its intent
into the code around it, including lines git merged without complaint; for new upstream code that
breaks, write a new patch, unless an existing patch's stated purpose already covers it (a patch
that adds missing standard includes takes the new ones too). To change a patch in the middle of
the queue, check out its commit, amend it, and replay the rest with
`git rebase --onto HEAD <old commit> queue`. Read the changelog for new behaviour in the code the
patches touch, and when `check()` does not reach it, test it on Windows directly: logic that
judges a program by its name, for one, may not expect the `.exe` suffix.

A new patch starts in the queue: commit the fix on top with the new file name as its subject,
write the file as a header plus `git -C $T/queue diff <commit>^ <commit>`, add it to `source=()`
and `prepare()`, and pass it to `finish` with the rest; `finish` verifies against the whole
queue, so it needs every patch file, the new ones included.

### Patches that live on a branch

When the patch headers say the series came from a branch (a fork, commit hashes, "rebased
onto <tag>"), that branch is the source of truth, and refreshing only the files would leave it
behind. Find the local clone that has it (the subjects show in `git log --all --format=%s`),
start a new branch for the new version from the old one, `git rebase --onto <new-tag>
<old-tag>` there, and regenerate the series with the command the old one was made with (the
headers or the recipe's comments say which, usually `git format-patch --zero-commit`), keeping
the file names. Never push; name the new branch in the hand-over.

### Patches that apply but may no longer be needed

Applying cleanly does not make a patch necessary. `msys2-patch-author` says to try dropping
each one on every bump, which is cheap for a small package. For a build that takes an hour,
drop a patch only on evidence: its `Upstream:` pull request was merged, its issue was closed, or
the changelog names the fix. Then build without it.

## Phase 5 — build and verify

Everything in `.claude/skills/msys2-packaging/done.md`, UCRT64 first. A build that fails gets classified with
`msys2-patch-diagnose`, and a new patch follows `msys2-patch-author`. The isolated test is
what catches a dependency MSYS2 has since dropped: a local build resolves against whatever is
installed here, so it passes here and fails in CI, which installs from the repositories alone.
On top of that:

- Compare with the published build: fetch only that file with `pacman -Swdd --noconfirm
  --cachedir <scratch>/old <pkgname>` and diff `bsdtar -tf` of old and new. Look for files that disappeared, `.pc` and
  CMake files, licenses, and above all **DLL names**. A renamed DLL breaks every package that
  links against the old name. Find those with `git grep -l <pkgname> -- '*/PKGBUILD'` and
  rebuild them with a `pkgrel` bump in the same hand-over.
- A C++ library can break its consumers without renaming anything. If the public headers turned
  a function `virtual`, added virtuals mid-class or changed data members, the vtable or the
  object layout moved, and every package here that subclasses those classes or calls through
  them gets the same rebuild, with a floor on the new release in its `depends`. A subclass breaks
  for certain: its vtable was laid out from the old headers.

## Phase 6 — hand over

Report for each package: old and new version; patches kept, refreshed, retired and added; pins
that moved; what was held and why, with the application judgement for each major; and what was
verified in which environment.

Draft one commit message per package, or one for a parent and the packages pinned to it:

```
<pkg>: Update to <version>

- Refresh the pkg-config patch
- Drop the test-path patch (merged upstream)
```

The subject is `<pkg>: Update to <version>`, or `<pkg>: Rebuild against <dep> <version>` for a
dependent rebuilt for an ABI change. The subject and two or three bullets stay within 52
columns; measure them (`awk '{print length}'`). Give no bullets when the subject says it all,
and none that narrate the work, such as which step of how many: the patch-by-patch detail and
the story belong in the report, not the message. Say that a library and the dependents rebuilt
for it must reach CI in one push, or the library is published first and the published
dependents break; and that the steps of a package that builds itself go one push each. Do not
commit: the maintainer commits by hand.

## Checklist

- [ ] target is the newest release in the current major; majors held unless the package is an
      application, with the reason stated
- [ ] packages pinned to another moved with it, dependencies before dependents
- [ ] a package that builds itself reaches the target from the published release, or goes
      through steps, each verified and pushed once the one before is published
- [ ] build-file diff and release notes read; nothing newly bundled, no license change
- [ ] `pkgver`, `pkgrel=1`, commit pins and `also pinned` variables updated; `updpkgsums`
- [ ] every patch kept, refreshed or retired, with `prepare()` printing no fuzz
- [ ] new behaviour in patched code tested on Windows; breakage fixed in new patches
- [ ] everything in `.claude/skills/msys2-packaging/done.md`
- [ ] file list compared with the published package; DLL renames and ABI changes followed up
- [ ] report and commit messages handed over; nothing committed
