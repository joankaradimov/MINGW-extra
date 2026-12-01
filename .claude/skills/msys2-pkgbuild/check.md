# `check()`

Every package has one. CI builds with `--nocheck`, so a local build is the only place a
package's tests ever run, and CI never installs `checkdepends`: `build()` must succeed
without them.

- **Upstream's suite first:** ctest, `meson test`, `make check`, `waf test`, a test program,
  a pytest suite. Many projects build theirs behind a switch (`BUILD_TESTS`, `BUILD_TESTING`,
  `<NAME>_BUILD_TESTS`, `-Dtests`); `.claude/skills/msys2-new-package/survey.sh` lists them.
  Turn it off in `build()`, whatever its default, and on in `check()`: reconfigure the same
  build directory (`cmake -D<NAME>=ON build-${MSYSTEM}`), build, then run the suite. Switched
  on in `build()`, a suite that needs `checkdepends` breaks CI's configure; never switched on,
  it passes with no tests at all. If the switch also changes what gets installed, build the
  tests in a directory of their own. A suite that needs the network is fine here.
- **Your own test where upstream has none,** or where its suite cannot run here, needing game
  data or paths on upstream's machine. Exercise what the package built: compile a consumer
  against the build tree and run it, or run the tool on real input. Ship the source beside
  the PKGBUILD as `test-<what>.<ext>`, listed in `source=()`.
- **Install nothing.** When the consumer needs the installed layout, `DESTDIR=` a stage
  inside `srcdir` and point it there.
- **A failure is a finding, not something to switch off.** Patch the harness when the harness
  is wrong, and the package when the package is.
