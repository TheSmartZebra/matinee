#!/bin/bash
# Run on a Mac, next to Matinee.app: signs it for running on this and other Macs (without an Apple account) and makes Matinee.dmg.
# ULMO packs tightest; macOS 10.15 and newer open it.
set -eu
cd "$(dirname "$0")"
find Matinee.app/Contents/Resources -type f \( -name '*.so' -o -name '*.dylib' -o -perm -100 \) -print0 | while IFS= read -r -d '' f; do
    case "$(file -b "$f")" in Mach-O*) printf '%s\0' "$f" ;; esac
done | xargs -0 -P 4 -n 20 codesign --force -s - 2>/dev/null
codesign --force -s - Matinee.app
codesign --verify --deep --strict Matinee.app
rm -rf image Matinee.dmg
mkdir image
mv Matinee.app "Read me first.txt" image/
ln -s /Applications image/Applications
hdiutil create -quiet -volname Matinee -srcfolder image -fs HFS+ -format ULMO Matinee.dmg
hdiutil verify -quiet Matinee.dmg
mv image/Matinee.app "image/Read me first.txt" .
rm -rf image
ls -l Matinee.dmg; shasum -a 256 Matinee.dmg
