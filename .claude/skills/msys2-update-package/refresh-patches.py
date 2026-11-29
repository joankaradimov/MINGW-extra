#!/usr/bin/env python3
"""Carry a package's patches from the old upstream tree to the new one.

start   Build a throwaway repository: the old tree, one commit per patch on
        top of it, and the new tree as a second child of the old one. Then
        rebase the patch commits onto the new tree. That is a three-way merge
        with the old tree as the base, so code upstream moved still applies,
        a change upstream already made leaves an empty commit (dropped), and
        a real conflict stops the rebase for you to resolve.
continue, skip
        After a conflict: go on once the files are resolved and added, or
        drop the patch the rebase stopped at.
finish  Once the rebase is through, say what became of each patch, rewrite
        the patch files that no longer apply exactly, and prove that the
        files now reproduce the rebased result on the new tree.

Run with MSYS2's python:
  python -I refresh-patches.py start    --work DIR --old TREE --new TREE PATCH...
  python -I refresh-patches.py continue --work DIR      (or skip)
  python -I refresh-patches.py finish   --work DIR --version X.Y PATCH...

PATCH... are the recipe's patch files in the order prepare() applies them,
from the top of the tree that prepare() cd's into (-p1, or --strip 0).
DIR is a new directory outside the package and outside both trees.
"""
import argparse
import os
import re
import shutil
import stat
import subprocess
import sys

IDENTITY = ["-c", "user.name=refresh-patches",
            "-c", "user.email=refresh-patches@localhost"]


def git(work, *args, env=None, check=True):
    p = subprocess.run(["git", "-C", work, *IDENTITY, *args],
                       capture_output=True, env=env)
    if check and p.returncode:
        sys.exit(f"git {' '.join(args)}: "
                 f"{p.stderr.decode('utf-8', 'replace').strip()}")
    return p


def out(p):
    return p.stdout.decode("utf-8", "replace").strip()


def _writable(func, path, *_):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=_writable)
        else:
            shutil.rmtree(path, onerror=_writable)
    else:
        try:
            os.remove(path)
        except PermissionError:
            _writable(os.remove, path)


def copy_tree(src, dst):
    """Copy a source tree, leaving out any .git (a nested one would be
    committed as a submodule link instead of as files)."""
    for entry in os.scandir(src):
        if entry.name == ".git":
            continue
        target = os.path.join(dst, entry.name)
        if entry.is_dir(follow_symlinks=False):
            shutil.copytree(entry.path, target, symlinks=True,
                            ignore=shutil.ignore_patterns(".git"))
        else:
            shutil.copy2(entry.path, target, follow_symlinks=False)


def commit_all(work, message):
    git(work, "add", "-A", "-f", ".")
    git(work, "commit", "-q", "--allow-empty", "--no-verify", "-m", message)


def rebase_state(work):
    return any(os.path.isdir(os.path.join(work, ".git", d))
               for d in ("rebase-merge", "rebase-apply"))


def report_stop(work):
    """Explain where a stopped rebase is and how to go on."""
    subject = out(git(work, "log", "-1", "--format=%s", "REBASE_HEAD", check=False))
    files = out(git(work, "diff", "--name-only", "--diff-filter=U")).splitlines()
    print(f"\nCONFLICT in {subject or 'a patch'}:")
    for f in files:
        print(f"  {f}")
    print(f"""
Resolve it in {work}, keeping the patch's intent on top of upstream's
change, then mark the files resolved and go on:
    git -C {work} add <files>
    python -I {sys.argv[0]} continue --work {work}
If upstream fixed the same problem its own way, drop the patch instead:
    python -I {sys.argv[0]} skip --work {work}""")


def resume(a):
    """Go on with a stopped rebase: after resolving, or by dropping the patch."""
    work = os.path.abspath(a.work)
    if not rebase_state(work):
        sys.exit("no rebase in progress")
    if a.command == "continue":
        left = out(git(work, "diff", "--name-only", "--diff-filter=U"))
        if left:
            sys.exit(f"still unresolved (git add them once resolved):\n{left}")
    r = git(work, "rebase", f"--{a.command}",
            env=dict(os.environ, GIT_EDITOR="true"), check=False)
    if r.returncode:
        if not rebase_state(work):
            sys.exit(f"git rebase failed: {r.stderr.decode('utf-8', 'replace')}")
        report_stop(work)
        sys.exit(2)
    print("\nThe rebase is through. Run finish.")


# ------------------------------------------------------------------ start

def start(a):
    work = os.path.abspath(a.work)
    if os.path.exists(work) and os.listdir(work):
        sys.exit(f"{work} is not empty")
    for tree in (a.old, a.new):
        if not os.path.isdir(tree):
            sys.exit(f"no such tree: {tree}")
    patches = [os.path.abspath(p) for p in a.patches]
    names = [os.path.basename(p) for p in patches]
    if len(set(names)) != len(names):
        sys.exit("two patches share a file name")

    os.makedirs(work, exist_ok=True)
    git(work, "init", "-q")
    for key, value in (("core.autocrlf", "false"), ("core.safecrlf", "false"),
                       ("core.longpaths", "true"), ("gc.auto", "0"),
                       ("advice.detachedHead", "false")):
        git(work, "config", key, value)
    # No line-ending conversion anywhere: CRLF sources keep their CRs, and
    # so do the hunks regenerated from them. diff and merge are set too, over
    # any .gitattributes in the tree: one that marks files "binary" would
    # otherwise stop them merging and turn their hunks into "Binary files
    # differ". info/attributes outranks every .gitattributes.
    with open(os.path.join(work, ".git", "info", "attributes"), "w") as f:
        f.write("* -text diff merge\n")

    copy_tree(a.old, work)
    commit_all(work, "old tree")
    git(work, "tag", "base")

    for path, name in zip(patches, names):
        p = subprocess.run(["patch", f"-p{a.strip}", "-N", "--binary",
                            "--no-backup-if-mismatch", "-i", path],
                           cwd=work, capture_output=True)
        text = p.stdout.decode("utf-8", "replace")
        if p.returncode:
            sys.exit(f"{name} does not apply to the old tree, so this is not "
                     f"how prepare() applies it:\n{text}")
        fuzz = " (needed fuzz on the old tree already)" if "fuzz" in text else ""
        print(f"applied {name}{fuzz}")
        commit_all(work, name)
    git(work, "branch", "queue")

    git(work, "checkout", "-q", "--detach", "base")
    for entry in os.scandir(work):
        if entry.name != ".git":
            remove(entry.path)
    copy_tree(a.new, work)
    commit_all(work, "new tree")
    git(work, "tag", "new")

    r = git(work, "rebase", "--empty=drop", "--onto", "new", "base", "queue",
            env=dict(os.environ, GIT_EDITOR="true"), check=False)
    if r.returncode:
        if not rebase_state(work):
            sys.exit(f"git rebase failed: {r.stderr.decode('utf-8', 'replace')}")
        report_stop(work)
        sys.exit(2)
    print("\nEvery patch rebased without a conflict. Run finish.")


# ------------------------------------------------------------------ finish

DIFF_START = re.compile(rb"(?:diff |--- |\+\+\+ |Index: |@@ )")
REFRESHED = re.compile(rb"Refreshed for \S.*\.\s*$")


def diff_args(strip):
    prefixes = ["--no-prefix"] if strip == 0 else ["--src-prefix=a/", "--dst-prefix=b/"]
    return ["diff", "--no-color", "--no-ext-diff", "--no-renames", *prefixes]


def apply_to(work, base, patch_files, strip):
    """Apply patch files to a commit's tree in a scratch index. Returns the
    resulting tree, or the name of the first file that did not apply."""
    env = dict(os.environ, GIT_INDEX_FILE=os.path.join(work, ".git", "refresh-index"))
    git(work, "read-tree", base, env=env)
    for path in patch_files:
        p = git(work, "apply", "--cached", f"-p{strip}", "--whitespace=nowarn",
                path, env=env, check=False)
        if p.returncode:
            return None, os.path.basename(path)
    return out(git(work, "write-tree", env=env)), None


def refreshed(work, sha, path, version, strip):
    """The patch file rebuilt from the rebased commit, its header kept."""
    with open(path, "rb") as f:
        lines = f.read().splitlines(keepends=True)
    first = next((i for i, l in enumerate(lines) if DIFF_START.match(l)), len(lines))
    head = lines[:first]
    # git format-patch ends the message with a line that is just "---",
    # followed by a diffstat; everything else has a plain comment header.
    sep = next((i for i, l in enumerate(head) if l.rstrip(b"\r\n") == b"---"), None)
    message = [l for l in (head[:sep] if sep is not None else head)
               if not REFRESHED.match(l)]
    while message and not message[-1].strip():
        message.pop()
    note = f"Refreshed for {version}.\n".encode()
    body = b"".join(message) + (b"\n" if message else b"") + note
    if sep is not None:
        diff = git(work, *diff_args(strip), "--stat", "--patch", f"{sha}^", sha).stdout
        return body + b"---\n" + diff
    diff = git(work, *diff_args(strip), f"{sha}^", sha).stdout
    return body + b"\n" + diff


def finish(a):
    work = os.path.abspath(a.work)
    if rebase_state(work):
        sys.exit("the rebase is still in progress: resolve it first")
    patches = [os.path.abspath(p) for p in a.patches]
    commits = {}
    for line in out(git(work, "log", "--reverse", "--format=%H %s", "new..queue")).splitlines():
        sha, _, subject = line.partition(" ")
        commits[subject] = sha
    names = {os.path.basename(p) for p in patches}
    for subject in commits:
        if subject not in names:
            print(f"warning: commit '{subject}' in the queue is not one of the patches")

    rows, survivors = [], []
    for path in patches:
        name = os.path.basename(path)
        sha = commits.get(name)
        if sha is None:
            rows.append(("retire", name, "nothing left of it: upstream has the "
                         "change, or the rebase skipped it"))
            continue
        survivors.append(path)
        tree, _ = apply_to(work, f"{sha}^", [path], a.strip)
        if tree == out(git(work, "rev-parse", f"{sha}^{{tree}}")):
            rows.append(("keep", name, "applies as it is"))
            continue
        text = refreshed(work, sha, path, a.version, a.strip)
        if not a.dry_run:
            with open(path, "wb") as f:
                f.write(text)
        rows.append(("refresh", name, "rewritten from the rebased commit"
                     + (" (dry run: not written)" if a.dry_run else "")))

    width = max(len(r[1]) for r in rows) if rows else 0
    for verdict, name, why in rows:
        print(f"{verdict:8} {name:{width}}  {why}")

    if a.dry_run:
        return
    tree, failed = apply_to(work, "new", survivors, a.strip)
    if failed:
        sys.exit(f"\nVERIFY FAILED: {failed} does not apply on top of the ones before it")
    if tree != out(git(work, "rev-parse", "queue^{tree}")):
        sys.exit("\nVERIFY FAILED: the patch files do not reproduce the rebased tree")
    print("\nverified: the kept and refreshed files, applied in order to the new "
          "tree, give exactly the rebased result")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start", help="build the repository and rebase")
    s.add_argument("--work", required=True)
    s.add_argument("--old", required=True, help="the old upstream tree, unpatched")
    s.add_argument("--new", required=True, help="the new upstream tree, unpatched")
    for name, text in (("continue", "go on after resolving a conflict"),
                       ("skip", "drop the patch the rebase stopped at")):
        sub.add_parser(name, help=text).add_argument("--work", required=True)
    f = sub.add_parser("finish", help="report and rewrite the patch files")
    f.add_argument("--work", required=True)
    f.add_argument("--version", required=True, help="for the 'Refreshed for' line")
    f.add_argument("--dry-run", action="store_true", help="report only")
    for p in (s, f):
        p.add_argument("--strip", type=int, choices=(0, 1), default=1)
        p.add_argument("patches", nargs="+", metavar="PATCH")
    a = ap.parse_args()
    {"start": start, "continue": resume, "skip": resume, "finish": finish}[a.command](a)


if __name__ == "__main__":
    main()
