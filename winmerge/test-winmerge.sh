#!/usr/bin/env bash
# Compares files, folders and archives with an installed WinMergeU.exe, and
# reads the reports and exit codes. Then opens each page of the options.
#
# Usage: test-winmerge.sh <prefix>
set -euo pipefail

winmerge=$(cd "$1" && pwd)/bin/WinMergeU.exe
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
# WebView2 keeps its files open for a moment after WinMerge has closed.
trap 'for _ in {1..20}; do rm -rf "${work}" 2> /dev/null && break; sleep 0.5; done' EXIT
cd "${work}"
# WebView2 keeps its profile here.
mkdir appdata
export APPDATA=$(cygpath -w "${work}/appdata")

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

# Each other kind of file has a DLL of its own.
printf 'one\0two\1' > left/data.bin
printf 'one\0tw0\1' > right/data.bin
run 1 "${work}/binary.html" left/data.bin right/data.bin -t binary
echo 'PASS: binary files'

base64 -d > left/image.png <<< 'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAK0lEQVR42mP8//8/AymAiYFEQHsNLCg8RkbsqpD8OQj9MBw0sOAK7yHkBwAQrAcfuhJLBQAAAABJRU5ErkJggg=='
base64 -d > right/image.png <<< 'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAK0lEQVR42mP8//8/AymAiYFEQHsNLMgcRkbsipC9OQj9MBw0sOAK7yHkBwAUqgcflTu4AQAAAABJRU5ErkJggg=='
run 1 "${work}/image.html" left/image.png right/image.png
[[ -s image.files/1_1_1.png ]] || fail 'the image report has no image'
echo 'PASS: images'

for type in zip 7z tar.xz; do
  for side in left right; do
    bsdtar -acf "${side}.${type}" -C "${side}" same.txt changed.txt
  done
  run 1 "${work}/${type}.html" "left.${type}" "right.${type}" -r
  grep -q '^changed.txt,.*different' "${type}.html" || fail "the report on .${type} files lacks the changed file"
done
echo 'PASS: archives'

if [[ -d $(cygpath -F 42)/Microsoft/EdgeWebView/Application ]]; then
  echo '<p>one</p>' > left/page.html
  echo '<p>two</p>' > right/page.html
  run 1 "${work}/page.html" left/page.html right/page.html -t webpage
  [[ -s page.files/1_1.pdf ]] || fail 'the web page report has no page'
  echo 'PASS: web pages'
else
  echo 'SKIP: web pages, without the WebView2 runtime'
fi

"$(cygpath -S)/WindowsPowerShell/v1.0/powershell.exe" -NoProfile -ExecutionPolicy Bypass \
  -File "$(cygpath -w "${here}/test-options.ps1")" "$(cygpath -w "${winmerge}")"
