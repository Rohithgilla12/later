#!/bin/sh
# release.sh VERSION: builds and tests later, then writes dist/ for a GitHub release. It publishes nothing.
set -eu
cd "$(dirname "$0")"
${BLOOD:-blood} build later.main -o bin/later
python3 test/correct.py
rm -rf dist; mkdir -p dist/later
cp bin/later LICENSE THIRD-PARTY.md dist/later/; cp -R licenses dist/later/
tar -czf dist/later-macos-arm64.tar.gz -C dist later
(cd dist && shasum -a 256 later-macos-arm64.tar.gz > later-macos-arm64.tar.gz.sha256 && cat later-macos-arm64.tar.gz.sha256)
echo "next: gh release create v$1 dist/later-macos-arm64.tar.gz dist/later-macos-arm64.tar.gz.sha256"
