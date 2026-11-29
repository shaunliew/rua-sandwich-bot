#!/usr/bin/env bash
# Builds and runs the pager host tests with the system C compiler.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
"${CC:-cc}" -std=c11 -Wall -Wextra -Werror -Imain \
    tests/test_pager_logic.c main/pager_logic.c -o "$tmp/test_pager_logic"
"$tmp/test_pager_logic"
"${CC:-cc}" -std=c11 -Wall -Wextra -Werror -Imain \
    tests/test_pager_sprites.c main/pager_sprites.c -o "$tmp/test_pager_sprites"
"$tmp/test_pager_sprites"
