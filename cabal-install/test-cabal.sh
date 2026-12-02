#!/bin/bash
# Build and run a small package offline with the cabal under test.
#   test-cabal.sh <cabal.exe> <empty work dir>
set -eu
cabal=$1
work=$2
mkdir -p "$work/hello"
export CABAL_DIR="$(cygpath -w "$work/cabal-dir")"

"$cabal" --version

cd "$work/hello"
cat > hello.cabal <<'EOF'
cabal-version: 3.0
name:          hello
version:       0.1
build-type:    Simple

executable hello
  main-is:          Main.hs
  build-depends:    base, containers, text
  default-language: Haskell2010
EOF
cat > Main.hs <<'EOF'
import qualified Data.Map.Strict as Map
import qualified Data.Text as T

main :: IO ()
main = do
  let m = Map.fromList [(T.pack "cabal", 3 :: Int), (T.pack "ghc", 9)]
  print (Map.toList m, sum (Map.elems m))
EOF
# Only the compiler's own packages: no index, no network.
printf 'packages: .\nactive-repositories: :none\n' > cabal.project

out=$("$cabal" -v0 run hello)
echo "$out"
[ "$out" = '([("cabal",3),("ghc",9)],12)' ]

# `cabal list` matches its pattern with regex-posix, linked to libsystre.
"$cabal" list --installed --simple-output 'CONTAIN' | tee list.out
grep -q '^containers ' list.out
