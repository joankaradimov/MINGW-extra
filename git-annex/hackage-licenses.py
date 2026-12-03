"""Install the license files of the Hackage packages linked into a cabal target.

usage: hackage-licenses.py <plan.json> <package> <component> <repo dir> <dest dir>

Follows library dependencies only (not build tools or Setup scripts) from the
target in cabal's plan.json.  Each package's license files are those its
.cabal file names, read from <repo dir>/<pkg>-<ver>.cabal when that revision
exists, else from the tarball; they go to <dest dir>/<pkg>/.  Prints each
package with its license field.
"""
import json
import re
import sys
import tarfile
from pathlib import Path

plan_path, target_pkg, target_comp, repo, dest = sys.argv[1:6]
repo, dest = Path(repo), Path(dest)
units = {u['id']: u for u in json.load(open(plan_path, encoding='utf-8'))['install-plan']}


def lib_depends(unit):
    if 'components' in unit:  # a whole-package unit (custom Setup)
        return [d for name, c in unit['components'].items() if name != 'setup'
                for d in c.get('depends', [])]
    return unit.get('depends', [])


start = [u for u in units.values()
         if u['pkg-name'] == target_pkg
         and (u.get('component-name') == target_comp
              or target_comp in u.get('components', {}))]
assert len(start) == 1, f'no unique unit for {target_pkg}:{target_comp}'
seen, todo = set(), [start[0]['id']]
while todo:
    uid = todo.pop()
    if uid in seen or uid not in units:
        continue
    seen.add(uid)
    todo.extend(lib_depends(units[uid]))

pkgs = sorted({(units[u]['pkg-name'], units[u]['pkg-version']) for u in seen
               if units[u].get('pkg-src', {}).get('type') == 'repo-tar'})


def field(text, name):
    """The values of a top-level .cabal field, comma- or space-separated."""
    out = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf'{name}\s*:(.*)', line, re.IGNORECASE)
        if not m:
            continue
        value = m.group(1)
        for cont in lines[i + 1:]:
            if not cont.strip() or not cont[0].isspace():
                break
            value += ' ' + cont
        out += [v for v in re.split(r'[,\s]+', value) if v]
    return out


for name, version in pkgs:
    pv = f'{name}-{version}'
    revised = repo / f'{pv}.cabal'
    with tarfile.open(repo / f'{pv}.tar.gz') as t:
        if revised.exists():
            text = revised.read_text(encoding='utf-8')
        else:
            text = t.extractfile(f'{pv}/{name}.cabal').read().decode('utf-8')
        text = text.replace('\r\n', '\n')
        files = field(text, 'license-file') + field(text, 'license-files')
        if not files:  # record what the .cabal file declares
            out = dest / name / 'LICENSE'
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(f'{pv} ships no license file.  Its .cabal file declares:\n\n'
                           + '\n'.join(l for l in text.splitlines()
                                       if re.match(r'(license|copyright|author)\s*:', l, re.I))
                           + '\n', encoding='utf-8')
        for f in files:
            data = t.extractfile(f'{pv}/{f}').read()
            out = dest / name / f
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    print(pv, ' '.join(field(text, 'license')))
