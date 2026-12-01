# Done

A package is done when all of this holds in every environment in its `mingw_arch`. The skills
point here rather than repeat the list.

- [ ] `.claude/skills/msys2-pkgbuild/lint.sh <package-dir>` prints no `ERROR`, and each `WARN`
      is fixed or has a comment in the PKGBUILD saying why it stays
- [ ] `check()` passes, and does what `.claude/skills/msys2-pkgbuild/check.md` asks of it
- [ ] `makepkg-mingw --cleanbuild --syncdeps --nocheck` succeeds with none of the
      `checkdepends` installed, as CI's build will
- [ ] the checks in `msys2-verify-package` pass
- [ ] the isolated smoke test passes (`msys2-test-isolated`)
- [ ] your report quotes the last `lint.sh` output
