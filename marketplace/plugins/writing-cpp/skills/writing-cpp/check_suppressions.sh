#!/usr/bin/env bash
# Shipped default from the writing-cpp plugin: flags suppressions that skip the project's rules.
#
# usage: check_suppressions.sh [--changed-since <rev>] <dir>...
#
# Prints one `path:line: rule` per finding on stdout, and `note:` lines on stderr.
# Exit 0 when clean, 1 when there are findings, 2 when it cannot run (ripgrep missing, a bad
# argument, or an unknown revision).
#
# Rules:
#   bare-nolint           NOLINT, NOLINTNEXTLINE or NOLINTBEGIN with no check list
#   nolint-no-reason      a check list with no `: reason` after it
#   nolint-unknown-check  a NOLINT naming a check `clang-tidy -list-checks` does not know
#   pragma-in-header      a `#pragma GCC|clang diagnostic` or `#pragma warning` in a header
#   wno-flag              a `-Wno-` or `/wd` flag in a CMake or make file
#   missing-invariant     reinterpret_cast, const_cast, memcpy or placement new with no
#                         `// INVARIANT: <reason>` comment on the line directly above
# NOLINTEND is exempt. Known limit: a valid alias name (for example
# bugprone-unchecked-string-to-number-conversion for cert-err34-c) is a real check name, so
# nolint-unknown-check passes it even though clang-tidy reports the other name and the
# suppression does nothing. That is a judgment item for review.
# Without clang-tidy that can run, nolint-unknown-check is skipped and the rest still apply.
# --changed-since reports only lines added since <rev> (git diff -U0, plus untracked files);
# outside a git work tree it prints a note and scans everything.

set -u

me=${0##*/}
src_glob='*.{cc,cpp,cxx,c++,h,hh,hpp,hxx,ipp,inl,tpp}'
hdr_glob='*.{h,hh,hpp,hxx,ipp,inl,tpp}'
build_globs=(-g 'CMakeLists.txt' -g '*.cmake' -g 'CMakePresets.json' -g 'CMakeUserPresets.json'
  -g 'Makefile' -g '*.mk' -g 'meson.build')
comment='(?://|/\*)[^\n]*?'
nolint='\bNOLINT(?:NEXTLINE|BEGIN)?'

die() {
  echo "$me: $*" >&2
  exit 2
}

rev=''
dirs=()
while [ $# -gt 0 ]; do
  case $1 in
    --changed-since)
      [ $# -ge 2 ] || die "--changed-since needs a revision"
      rev=$2
      shift 2
      ;;
    -h | --help)
      sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    -*) die "unknown option: $1" ;;
    *)
      dirs+=("$1")
      shift
      ;;
  esac
done
[ ${#dirs[@]} -gt 0 ] || die "usage: $me [--changed-since <rev>] <dir>..."
command -v rg >/dev/null 2>&1 || die "ripgrep (rg) is required and was not found on PATH"

rg --pcre2-version >/dev/null 2>&1 || die "ripgrep (rg) needs PCRE2 support (rg -P) and has none"

work=$(mktemp -d) || die "cannot create a temporary directory"
trap 'rm -rf "$work"' EXIT
scan_out=$work/scan
final=$work/final
known=$work/known
: >"$final"

# The checks clang-tidy knows, once. Without it the unknown-check rule is skipped.
have_known=0
if command -v clang-tidy >/dev/null 2>&1 &&
  (cd "$work" && clang-tidy -checks='*' -list-checks 2>/dev/null) |
  sed -n 's/^[[:space:]]\{1,\}\([A-Za-z0-9_.-]\{1,\}\)$/\1/p' >"$known" &&
  [ -s "$known" ]; then
  have_known=1
else
  echo "note: clang-tidy did not run, so rule nolint-unknown-check was skipped" >&2
fi

# scan <rg args>: run rg over the current directory into $scan_out. rg exits 1 for "no match";
# any higher status means rg itself failed, which must never read as a clean result.
scan() {
  local status
  rg -nP --no-heading --color never --no-messages "$@" . >"$scan_out"
  status=$?
  [ "$status" -le 1 ] || die "rg failed with status $status; refusing to report a clean result"
}

# emit <rule>: turn `./path:line:text` on stdin into `<abs path>:<line>\t<shown path>:<line>: rule`.
emit() {
  awk -v abs="$abs" -v disp="$disp" -v rule="$1" '
    {
      if (!match($0, /:[0-9]+:/)) next
      path = substr($0, 1, RSTART - 1)
      sub(/^\.\//, "", path)
      num = substr($0, RSTART + 1, RLENGTH - 2)
      printf "%s/%s:%s\t%s%s:%s: %s\n", abs, path, num, disp, path, num, rule
    }' >>"$found"
}

has_invariant_above() { # <file> <line>
  [ "$2" -gt 1 ] || return 1
  sed -n "$(($2 - 1))p" "$1" | grep -Eq '^[[:space:]]*//[[:space:]]*INVARIANT:[[:space:]]*[^[:space:]]'
}

# changed_lines <abs dir>: write `<abs path>:<line>` for every added line to $changed; return 1
# when <abs dir> is not in a git work tree.
changed_lines() {
  local top rel
  top=$(git -C "$1" rev-parse --show-toplevel 2>/dev/null) || return 1
  git -C "$top" rev-parse --verify --quiet "$rev^{commit}" >/dev/null || die "unknown revision: $rev"
  git -C "$top" -c core.quotepath=off diff -U0 --no-color --no-ext-diff "$rev" -- 2>/dev/null |
    awk -v top="$top" '
      /^\+\+\+ / {
        # git ends the name of a path with a space in a tab, and C-quotes unusual names.
        name = substr($0, 5)
        sub(/\t$/, "", name)
        if (name ~ /^"/) {
          name = substr(name, 2, length(name) - 2)
          gsub(/\\"/, "\"", name)
          gsub(/\\\\/, "\\", name)
        }
        file = (name == "/dev/null") ? "" : substr(name, 3)
        next
      }
      /^@@/ {
        if (file == "" || !match($0, /\+[0-9]+(,[0-9]+)?/)) next
        n = split(substr($0, RSTART + 1, RLENGTH - 1), part, ",")
        count = (n > 1) ? part[2] : 1
        for (i = 0; i < count; i++) print top "/" file ":" part[1] + i
      }' >"$changed"
  git -C "$top" ls-files -z --others --exclude-standard | while IFS= read -r -d '' rel; do
    awk -v key="$top/$rel" '{ print key ":" NR }' "$top/$rel" >>"$changed"
  done
  return 0
}

base=$PWD
for dir in "${dirs[@]}"; do
  cd "$base" || die "cannot return to $base"
  [ -d "$dir" ] || die "not a directory: $dir"
  abs=$(cd "$dir" && pwd -P) || die "cannot enter $dir"
  case $dir in
    . | ./) disp='' ;;
    *) disp="${dir%/}/" ;;
  esac
  found=$work/found
  changed=$work/changed
  : >"$found"
  : >"$changed"
  use_changed=0
  if [ -n "$rev" ]; then
    if changed_lines "$abs"; then
      use_changed=1
    else
      echo "note: $dir is not in a git work tree, so --changed-since scans every line" >&2
    fi
  fi

  cd "$abs" || die "cannot enter $abs"

  scan -g "$src_glob" "$comment$nolint(?![A-Za-z0-9_(])"
  emit bare-nolint <"$scan_out"
  scan -g "$src_glob" "$comment$nolint"'\([^)]*\)(?!\s*:\s*\S)'
  emit nolint-no-reason <"$scan_out"
  scan -g "$hdr_glob" '^\s*#\s*pragma\s+(?:(?:GCC|clang)\s+diagnostic\b|warning\b)'
  emit pragma-in-header <"$scan_out"
  scan "${build_globs[@]}" '^(?!\s*#).*?(?<![\w-])-Wno-[A-Za-z0-9_+-]+|(?<![\w/])/wd\d+'
  emit wno-flag <"$scan_out"

  if [ "$have_known" -eq 1 ]; then
    scan -o -r "\$1" -g "$src_glob" "$comment$nolint"'\(([^)]*)\)'
    awk -v known="$known" '
        BEGIN { while ((getline name < known) > 0) ok[name] = 1 }
        {
          if (!match($0, /:[0-9]+:/)) next
          head = substr($0, 1, RSTART + RLENGTH - 1)
          count = split(substr($0, RSTART + RLENGTH), names, ",")
          for (i = 1; i <= count; i++) {
            name = names[i]
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", name)
            if (name == "" || index(name, "*") || name ~ /^clang-diagnostic-/) continue
            if (!(name in ok)) { print head; break }
          }
        }' "$scan_out" | emit nolint-unknown-check
  fi

  scan -g "$src_glob" '^(?!\s*(?://|/\*|\*)).*(?:\b(?:reinterpret_cast|const_cast)\s*<|\bmemcpy\s*\(|\bnew\s*\((?!\s*(?:std::)?nothrow\b))'
  awk '{ if (match($0, /:[0-9]+:/)) { p = substr($0, 1, RSTART - 1); sub(/^\.\//, "", p); print p "\t" substr($0, RSTART + 1, RLENGTH - 2) } }' "$scan_out" |
    while IFS=$'\t' read -r path num; do
      has_invariant_above "$path" "$num" || printf './%s:%s:\n' "$path" "$num"
    done | emit missing-invariant

  if [ "$use_changed" -eq 1 ]; then
    awk -F'\t' 'NR == FNR { keep[$1] = 1; next } $1 in keep' "$changed" "$found" >>"$final"
  else
    cat "$found" >>"$final"
  fi
done

cut -f2 "$final" | sort -t: -k1,1 -k2,2n -k3,3 | uniq >"$work/report"
if [ -s "$work/report" ]; then
  cat "$work/report"
  exit 1
fi
exit 0
