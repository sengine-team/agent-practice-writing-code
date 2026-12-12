BEGIN { depth = 0; block = 0; in_comment = 0; in_string = 0; string_char = ""; pending_var = 0 }
{
  line = $0
  cleaned = ""
  i = 1
  n = length(line)
  while (i <= n) {
    two = substr(line, i, 2)
    c = substr(line, i, 1)
    if (in_comment) {
      if (two == "*/") {
        in_comment = 0
        i += 2
        continue
      }
      i++
      continue
    }
    if (in_string) {
      cleaned = cleaned " "
      if (c == "\\") {
        i += 2
        continue
      }
      if (c == string_char) in_string = 0
      i++
      continue
    }
    if (two == "/*") {
      in_comment = 1
      i += 2
      continue
    }
    if (c == "\"" || c == "'") {
      in_string = 1
      string_char = c
      cleaned = cleaned " "
      i++
      continue
    }
    cleaned = cleaned c
    i++
  }
  line = cleaned
  if (line ~ /!important/) {
    printf "%s:%d: important: avoid !important\n", FILENAME, NR
  }
  n = split(line, chars, "")
  chunk = ""
  for (i = 1; i <= n; i++) {
    c = chars[i]
    if (c == "{") {
      depth++
      if (depth >= 1) {
        block++
        delete seen
      }
      chunk = ""
    } else if (c == "}") {
      _decl(chunk)
      chunk = ""
      if (depth > 0) depth--
    } else if (c == ";") {
      _decl(chunk)
      chunk = ""
    } else if (depth >= 1) {
      chunk = chunk c
    }
  }
  _decl(chunk)
  if (pending_var) {
    pending_buf = pending_buf " " line
    if (_closed_var(pending_buf)) {
      _report_var(pending_buf, pending_nr)
      pending_var = 0
    }
  } else {
    rest = line
    while (match(rest, /[Vv][Aa][Rr]\(/)) {
      start = RSTART
      chunk = substr(rest, start)
      if (_closed_var(chunk)) {
        _report_var(chunk, NR)
        rest = substr(rest, start + 4)
      } else {
        pending_var = 1
        pending_buf = chunk
        pending_nr = NR
        break
      }
    }
  }
}
END {
  if (pending_var) {
    printf "%s:%d: var: unclosed var()\n", FILENAME, pending_nr
  }
}
function _report_var(text, nr) {
  if (text !~ /^[Vv][Aa][Rr]\([[:space:]]*--[A-Za-z0-9_-]+/) {
    printf "%s:%d: var: broken var() name\n", FILENAME, nr
  }
}
function _closed_var(text,    i, n, depth, c) {
  n = length(text)
  depth = 0
  for (i = 1; i <= n; i++) {
    c = substr(text, i, 1)
    if (c == "(") depth++
    else if (c == ")") {
      depth--
      if (depth == 0) return 1
    }
  }
  return 0
}
function _decl(text,    prop) {
  if (depth < 1 || text !~ /:/) return
  prop = text
  sub(/:.*/, "", prop)
  gsub(/^[[:space:]]+|[[:space:]]+$/, "", prop)
  if (prop == "" || prop ~ /^@/ || prop ~ /[{}]/) return
  key = block SUBSEP tolower(prop)
  if (key in seen) {
    printf "%s:%d: duplicate: duplicate property %s\n", FILENAME, NR, tolower(prop)
  } else {
    seen[key] = 1
  }
}
