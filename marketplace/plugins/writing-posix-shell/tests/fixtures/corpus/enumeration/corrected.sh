#!/bin/sh
set -eu
# find passes pathnames in argv without encoding them as newline-separated text.
# Test instrumentation supplies an executable wrapper preserving the selected argv.
: "${TEST_INTERPRETER:?selected interpreter adapter required}"
find . -type f ! -name .nobackup -exec "$TEST_INTERPRETER" "${0%/*}/print-paths.sh" {} +
