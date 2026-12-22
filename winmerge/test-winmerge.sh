#!/usr/bin/env bash
# Compares two files and two folders with an installed WinMergeU.exe, and
# reads the reports and exit codes.
#
# Usage: test-winmerge.sh <prefix>
set -euo pipefail

winmerge=$(cd "$1" && pwd)/bin/WinMergeU.exe
work=$(mktemp -d)
trap 'rm -rf "${work}"' EXIT
cd "${work}"

fail() { echo "FAIL: $*" >&2; exit 1; }

# run <expected exit code> <report> <left> <right> [option]...
run() {
  local expected=$1 report=$2 left=$3 right=$4 status=0
  shift 4
  timeout 60 "${winmerge}" -noninteractive -noprefs -enableexitcode -u "$@" \
    -or "$(cygpath -w "${report}")" "$(cygpath -w "${left}")" "$(cygpath -w "${right}")" || status=$?
  [[ ${status} == "${expected}" ]] || fail "${left} ${right}: exit code ${status}, expected ${expected}"
  [[ -s ${report} ]] || fail "${left} ${right}: no report"
}

mkdir -p left/sub right/sub
printf 'one\ntwo\nthree\n' | tee left/same.txt > right/same.txt
printf 'one\ntwo\nthree\n' > left/changed.txt
printf 'one\n2\nthree\nfour\n' > right/changed.txt
printf 'x\n' > left/sub/only-left.txt
printf 'y\n' > right/only-right.txt

run 0 "${work}/same.html" "${work}/left/same.txt" "${work}/right/same.txt"
run 1 "${work}/changed.html" "${work}/left/changed.txt" "${work}/right/changed.txt"
grep -q 'four' changed.html || fail 'the file report lacks the added line'

# The report has what the folder view shows, where subfolders start collapsed.
run 1 "${work}/folders.html" "${work}/left" "${work}/right" -r -cfg Settings/DirViewExpandSubdirs=1
for name in same.txt changed.txt only-left.txt only-right.txt; do
  grep -q "${name}" folders.html || fail "the folder report lacks ${name}"
done
grep -qi 'identical' folders.html || fail 'no identical file in the folder report'

echo 'PASS: files and folders'
