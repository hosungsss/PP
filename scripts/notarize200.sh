#!/bin/bash
# Run only for a separately built, Developer ID signed distribution package.
set -euo pipefail
[[ "$(uname -s)" == Darwin && "$#" == 2 && -f "$1" && "$1" == *.pkg ]]
pkgutil --check-signature "$1"
xcrun notarytool submit "$1" --keychain-profile "$2" --wait --output-format json | python3 -c 'import json,sys; r=json.load(sys.stdin);print(r["id"],r["status"]);sys.exit(r["status"]!="Accepted")'
xcrun stapler staple "$1"
xcrun stapler validate "$1"
spctl --assess --type install --verbose "$1"
shasum -a 256 "$1"
