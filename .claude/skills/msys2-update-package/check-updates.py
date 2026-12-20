#!/usr/bin/env python3
"""Check the recipes committed in MINGW-extra for newer upstream versions.

For each */PKGBUILD at HEAD: fetch upstream's index of versions from the
recipe's first remote source, find the entry that source names (the current
version, in upstream's own spelling), and sort every other entry into older,
newer, undetermined or ignored. Newer entries in another major version
(0.x minors count as majors) are reported apart: they are never applied
without a decision. A pinned commit is compared with the branch HEAD
instead. Nothing is written except the optional JSON report.

Run with MSYS2's python, from the top of the checkout:
  python -I .claude/skills/msys2-update-package/check-updates.py [--json FILE] [PKG...]
"""
import argparse
import concurrent.futures as cf
import functools
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "pkg-version-check"
TIMEOUT = 60
MAX_BYTES = 16 << 20

# ---------------------------------------------------------------- recipes

DUMP = r'''
MINGW_PACKAGE_PREFIX=mingw-w64-ucrt-x86_64 MINGW_PREFIX=/ucrt64
CARCH=x86_64 MSYSTEM=UCRT64 MINGW_CHOST=x86_64-w64-mingw32
eval "$PKGBUILD_TEXT" >/dev/null 2>&1
printf 'pkgver\t%s\n' "$pkgver"
printf 'pkgrel\t%s\n' "$pkgrel"
for s in "${source[@]}"; do printf 'source\t%s\n' "$s"; done
for v in $(compgen -v _); do
  [[ $v =~ ^_[A-Za-z0-9] ]] || continue
  [[ $(declare -p "$v" 2>/dev/null) =~ ^declare\ -[^\ ]*[aA] ]] && continue
  printf 'var\t%s\t%s\n' "$v" "${!v//$'\n'/ }"
done
'''


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True,
                          capture_output=True, text=True).stdout


def recipes(repo):
    """Package directories with a PKGBUILD committed at HEAD."""
    files = git(repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    return sorted(f.split("/")[0] for f in files
                  if re.fullmatch(r"[^/]+/PKGBUILD", f))


def read_recipe(repo, pkg):
    text = git(repo, "show", f"HEAD:{pkg}/PKGBUILD")
    env = dict(os.environ, PKGBUILD_TEXT=text)
    out = subprocess.run(["bash", "-c", DUMP], env=env, capture_output=True,
                         text=True, cwd=os.path.join(repo, pkg)).stdout
    r = {"pkgver": "", "pkgrel": "", "sources": [], "vars": {}}
    for line in out.splitlines():
        kind, _, rest = line.partition("\t")
        if kind == "source":
            r["sources"].append(rest)
        elif kind == "var":
            name, _, value = rest.partition("\t")
            r["vars"][name] = value
        elif kind in ("pkgver", "pkgrel"):
            r[kind] = rest
    return r


def source_url(entry):
    return entry.split("::", 1)[1] if "::" in entry else entry


def is_remote(url):
    return re.match(r"^(?:git\+)?[a-z][a-z0-9+.-]*://", url) is not None


def git_remote(url):
    """The repository of a source that makepkg clones with git, else None."""
    m = re.match(r"(?:git\+|(?=git://))([^#]+)", url)
    return m[1] if m else None

# ---------------------------------------------------------------- fetching


def http_get(url, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if accept:
        req.add_header("Accept", accept)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read(MAX_BYTES).decode("utf-8", errors="replace")


def ls_remote(remote, options=(), patterns=()):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0",
               GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=20")
    p = subprocess.run(["git", "ls-remote", *options, remote, *patterns], env=env,
                       capture_output=True, text=True, timeout=120)
    if p.returncode:
        err = p.stderr.strip().splitlines()
        why = next((l for l in err if l.startswith(("fatal:", "ERROR:"))),
                   err[-1] if err else f"exit {p.returncode}")
        raise RuntimeError(f"git ls-remote {remote}: {why}")
    return [line.split("\t", 1) for line in p.stdout.splitlines() if "\t" in line]


@functools.lru_cache(maxsize=None)
def git_tags(remote):
    return tuple(ref[len("refs/tags/"):]
                 for _, ref in ls_remote(remote, options=("--tags", "--refs")))


@functools.lru_cache(maxsize=None)
def git_head(remote):
    refs = ls_remote(remote, patterns=("HEAD",))
    if not refs:
        raise RuntimeError(f"{remote} has no HEAD")
    return refs[0][0]


ARCHIVE = (r"[\w.+~-]+?\.(?:tar\.(?:gz|xz|bz2|zst|lz|lzma)|tgz|tbz2?|txz|zip|7z)"
           r"(?![\w.])")


@functools.lru_cache(maxsize=None)
def listing(url):
    return tuple(sorted(set(re.findall(ARCHIVE, urllib.parse.unquote(http_get(url))))))


@functools.lru_cache(maxsize=None)
def folders(url):
    """The folders directly under a directory listing."""
    def path(u):
        return urllib.parse.unquote(urllib.parse.urlsplit(u).path)
    hrefs = re.findall(r"""href\s*=\s*["']?([^"'\s>]+)""", http_get(url), re.I)
    paths = (path(urllib.parse.urljoin(url, html.unescape(h))) for h in hrefs)
    return tuple(sorted({p[len(path(url)):-1] for p in paths
                         if re.fullmatch(re.escape(path(url)) + r"[^/]+/", p)}))


@functools.lru_cache(maxsize=None)
def pypi_releases(project):
    """The releases with files, and apart the yanked ones with the reason
    given: never a target, but they can still be the current release."""
    data = json.loads(http_get(f"https://pypi.org/pypi/{project}/json"))
    entries, yanked = [], {}
    for v, files in data["releases"].items():
        if not files:
            continue
        if all(f.get("yanked") for f in files):
            yanked[v] = next((f["yanked_reason"] for f in files
                              if f.get("yanked_reason")), "")
        else:
            entries.append(v)
    return tuple(entries), yanked


def github_api(path):
    return json.loads(http_get("https://api.github.com/" + path,
                               accept="application/vnd.github+json"))

# ---------------------------------------------------------------- versions

TOKEN = re.compile(r"\d+(?:\.\d+)*|\D+")
ARCHIVE_EXT = re.compile(r"\.(?:tar\.(?:gz|xz|bz2|zst|lz|lzma)|tgz|tbz2?|txz|zip|7z)$")
DATE = re.compile(r"(?<!\d)(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?!\d)")


def norm(s):
    """Drop an archive extension and a leading v before a digit."""
    return re.sub(r"^[vV](?=\d)", "", ARCHIVE_EXT.sub("", s))


def tokens(s):
    return TOKEN.findall(s)


def shape(s):
    """The text between the numbers, and which numbers carry a date: the
    snapshot 2.0.20260917 must not pass for a release after 1.9."""
    return tuple(("#date" if DATE.search(t) else "#") if t[0].isdigit() else t
                 for t in tokens(s))


def numbers(s):
    return [tuple(int(x) for x in t.split(".")) for t in tokens(s) if t[0].isdigit()]


def name(s):
    return re.match(r"\D*", s)[0]


def classify(entry, current):
    """Sort one index entry relative to the current one."""
    e, c = norm(entry), norm(current)
    if e == c:
        return "same"
    if not re.search(r"\d", e) or name(e) != name(c):
        return "ignored"            # not a version, or another product
    if shape(e) == shape(c):
        a, b = numbers(e), numbers(c)
        return "newer" if a > b else "older" if a < b else "same"
    # Different text between the numbers: only the leading number can say.
    return "undetermined" if numbers(e)[0] > numbers(c)[0] else "older"


def major(v):
    """The part of a version whose change is a major: the first number, or
    the first two when it is 0. None for dates and build numbers."""
    first = numbers(norm(v))[0]
    if first[0] >= 1000:
        return None
    return first[:2] if first[0] == 0 else first[:1]


def current_entry(entries, url):
    """The longest index entry the source URL names."""
    hits = [t for t in entries
            if re.search(r"(?<![\w.])" + re.escape(t) + r"(?!\w)", url)]
    return max(hits, key=len) if hits else None


def sort_index(entries, current):
    buckets = {"newer": [], "older": [], "same": [], "undetermined": [], "ignored": []}
    for e in entries:
        if e != current:
            buckets[classify(e, current)].append(e)
    key = lambda e: numbers(norm(e))
    newer = sorted(buckets["newer"], key=key)
    top = max([numbers(norm(current))[0]] + [numbers(norm(e))[0] for e in newer])
    undetermined = sorted((e for e in buckets["undetermined"]
                           if numbers(norm(e))[0] > top), key=key)
    m = major(current)
    majors = [e for e in newer if m is not None and major(e) != m]
    newer = [e for e in newer if e not in majors]
    return (newer, majors, undetermined,
            len(buckets["older"]), len(buckets["ignored"]))


def version_folders(url, current):
    """The folders in a download URL named after the version of the file, or
    after the start of it (1.2/foo-1.2.3.tar.gz), innermost first: the URL
    they are in, and their name."""
    parts = url.split("/")
    file = norm(current)
    for i in range(len(parts) - 2, 2, -1):
        folder = urllib.parse.unquote(parts[i])
        if name(norm(folder)) in ("", name(file)) and any(
                v[:len(n)] == n for n in numbers(norm(folder)) for v in numbers(file)):
            yield "/".join(parts[:i]) + "/", folder

# ---------------------------------------------------------------- probes

GITHUB = re.compile(r"^(?:git\+)?(?:https?|ssh|git)://(?:git@)?github\.com/"
                    r"([^/]+)/([^/#?]+?)(?:\.git)?(?=[/#?]|$)")


def find_pin(url, vars_, pkgver):
    m = re.search(r"#commit=([0-9a-f]{7,40})", url) or \
        re.search(r"/archive/([0-9a-f]{40})\.", url)
    if m:
        return m[1]
    if git_remote(url) and "#" not in url:
        if re.fullmatch(r"[0-9a-f]{7,40}", vars_.get("_commit", "")):
            return vars_["_commit"]
        m = re.search(r"\.g?([0-9a-f]{7,40})$", pkgver)
        if m:
            return m[1]
    return None


def probe_commit(remote, gh, pin):
    head = git_head(remote)
    res = {"index": "commit", "current": pin[:10], "head": head[:10]}
    if head.startswith(pin) or pin.startswith(head):
        res["status"] = "current"
        return res
    # HEAD is newer only when the pin is its ancestor; anything else
    # (diverged, rewritten, no way to compare) cannot be ordered.
    res["status"] = "review"
    if not gh:
        res["notes"] = ["HEAD differs; only GitHub pins can be compared"]
        return res
    owner, repo = gh
    notes = []
    try:
        cmp = github_api(f"repos/{owner}/{repo}/compare/{pin}...{head}")
        if cmp["status"] == "ahead":
            res["status"] = "update"
            notes.append(f"{cmp['ahead_by']} commits ahead of the pin")
        elif cmp["status"] == "identical":
            res["status"] = "current"
        else:
            notes.append(f"the pin is not an ancestor of HEAD ({cmp['status']})")
        last = cmp["commits"][-1]["commit"] if cmp.get("commits") else None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        notes.append("history rewritten: the pin is not an ancestor of HEAD"
                     if "No common ancestor" in body else f"compare: HTTP {e.code}")
        last = None
    except (urllib.error.URLError, KeyError, ValueError) as e:
        notes.append(f"compare: {e}")
        last = None
    if last is None:
        try:
            last = github_api(f"repos/{owner}/{repo}/commits/{head}")["commit"]
        except (urllib.error.URLError, KeyError, ValueError):
            last = None
    if last:
        title = last["message"].splitlines()[0][:72]
        notes.append(f"HEAD {last['committer']['date'][:10]} \"{title}\"")
    res["notes"] = notes
    return res


def probe(recipe):
    remote_sources = [source_url(s) for s in recipe["sources"]
                      if is_remote(source_url(s))]
    if not remote_sources:
        return {"status": "error", "error": "no remote source"}
    url = remote_sources[0]
    res = {"source": url}
    gh = GITHUB.match(url)
    gh = (gh[1], gh[2]) if gh else None

    pin = find_pin(url, recipe["vars"], recipe["pkgver"])
    if pin:
        if gh:
            remote = f"git@github.com:{gh[0]}/{gh[1]}.git"
        elif git_remote(url):
            remote = git_remote(url)
        else:
            return dict(res, status="error", error=f"no way to find HEAD for {url}")
        return dict(res, **probe_commit(remote, gh, pin))

    m = re.search(r"#tag=([^&?]+)", url)
    withdrawn = {}
    if gh:
        kind, entries = "github tags", git_tags(f"git@github.com:{gh[0]}/{gh[1]}.git")
    elif git_remote(url):
        kind, entries = "git tags", git_tags(git_remote(url))
    elif (p := re.search(r"(?:pypi\.org|pythonhosted\.org)/packages/source/./([^/]+)/", url)):
        kind, (entries, withdrawn) = "pypi", pypi_releases(p[1])
    elif (s := re.search(r"downloads\.sourceforge\.net/(?:project/)?([^/]+)/", url)
               or re.search(r"sourceforge\.net/projects/([^/]+)/files/", url)):
        kind = "sourceforge"
        entries = listing(f"https://sourceforge.net/projects/{s[1]}/rss?path=/")
    else:
        kind, entries = "listing", listing(url.rsplit("/", 1)[0] + "/")
    res["index"] = kind

    current = m[1] if m else current_entry(tuple(entries) + tuple(withdrawn), url)
    if current in withdrawn:
        # Upstream withdrew the release we ship: sort the rest against it,
        # and never let it pass as current.
        entries = tuple(entries) + (current,)
        reason = withdrawn[current]
        res["notes"] = ["the current release was withdrawn"
                        + (f": {reason}" if reason else "")]
    if current is None or current not in entries:
        return dict(res, status="error",
                    error=f"the current version is not in the {kind} index "
                          f"({len(entries)} entries)")
    newer, majors, undetermined, older, ignored = sort_index(entries, current)
    if kind == "listing":
        # A file in a folder of its own version has only that version beside
        # it; the others are in the folders next to that one.
        for parent, folder in version_folders(url, current):
            siblings = folders(parent)
            if folder not in siblings:
                return dict(res, status="error",
                            error=f"{folder}/ is not in the listing of {parent} "
                                  f"({len(siblings)} folders)")
            found = sort_index(siblings, folder)
            for bucket, more in zip((newer, majors, undetermined), found):
                bucket += [e + "/" for e in more]
            older += found[3]
            ignored += found[4]
    res.update(current=current, newer=newer, majors=majors,
               undetermined=undetermined, older=older, ignored=ignored,
               status="update" if newer else "major" if majors
               else "review" if undetermined or current in withdrawn else "current")
    return res


def other_pins(recipe):
    """Version variables used by the sources after the first remote one."""
    remote = [source_url(s) for s in recipe["sources"] if is_remote(source_url(s))]
    first, rest = (remote[0], remote[1:]) if remote else ("", [])
    pins = {k: v for k, v in recipe["vars"].items()
            if re.fullmatch(r"[\w.+~-]{3,}", v) and re.search(r"\d", v)
            and v not in first and any(v in u for u in rest)}
    return pins, len(rest)


def check(repo, pkg):
    try:
        recipe = read_recipe(repo, pkg)
        res = probe(recipe)
    except (OSError, RuntimeError, ValueError, KeyError,
            subprocess.SubprocessError, urllib.error.URLError) as e:
        recipe, res = None, {"status": "error", "error": f"{type(e).__name__}: {e}"}
    res["package"] = pkg
    if recipe:
        res["pkgver"] = f"{recipe['pkgver']}-{recipe['pkgrel']}"
        if res["status"] in ("update", "major", "review"):
            res["also_pinned"], res["other_sources"] = other_pins(recipe)
    return res

# ---------------------------------------------------------------- report

ORDER = {"update": 0, "major": 1, "review": 2, "error": 3, "current": 4}


def describe(r):
    lines = []
    if r.get("index") == "commit":
        lines.append(f"pin {r['current']}, HEAD {r['head']}")
        lines += r.get("notes", [])
    elif r["status"] == "error":
        lines.append(r["error"])
    else:
        head = f"{r['current']}"
        if r["newer"]:
            more = len(r["newer"]) - 1
            head += f" -> {r['newer'][-1]}"
            if more:
                head += f"  (also newer: {', '.join(r['newer'][-4:-1])}" \
                        f"{', ...' if more > 3 else ''})"
        lines.append(head)
        if r["majors"]:
            n = len({major(e) for e in r["majors"]})
            lines.append(f"major: {r['majors'][-1]}"
                         + (f"  (newest of {n} major versions)" if n > 1 else ""))
        if r["undetermined"]:
            lines.append("undetermined: " + ", ".join(r["undetermined"]))
        lines += r.get("notes", [])
    if r.get("also_pinned"):
        lines.append("also pinned: " + ", ".join(f"{k}={v}" for k, v in
                                                 r["also_pinned"].items()))
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("packages", nargs="*", help="only these package directories")
    ap.add_argument("--repo", default=".", help="the MINGW-extra checkout")
    ap.add_argument("--json", help="also write the results to this file")
    ap.add_argument("--jobs", type=int, default=8)
    args = ap.parse_args()

    pkgs = recipes(args.repo)
    if args.packages:
        unknown = set(args.packages) - set(pkgs)
        if unknown:
            sys.exit(f"not committed recipes: {', '.join(sorted(unknown))}")
        pkgs = args.packages
    with cf.ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda p: check(args.repo, p), pkgs))

    results.sort(key=lambda r: (ORDER[r["status"]], r["package"]))
    width = max(len(r["package"]) for r in results)
    current = [r["package"] for r in results if r["status"] == "current"]
    for r in results:
        if r["status"] == "current":
            continue
        lines = describe(r)
        print(f"{r['status'].upper():7} {r['package']:{width}}  {lines[0]}")
        for line in lines[1:]:
            print(f"{'':7} {'':{width}}  {line}")
    if current:
        print(f"current ({len(current)}): {', '.join(current)}")
    counts = {s: sum(r["status"] == s for r in results) for s in ORDER}
    print(", ".join(f"{n} {s}" for s, n in counts.items()))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
