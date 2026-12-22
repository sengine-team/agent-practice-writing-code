#!/bin/sh
set -eu
if grep needle /dev/null; then
	printf '%s\n' matched
else
	status=$?
	case $status in 1) printf '%s\n' 'no match' ;; *) exit "$status" ;; esac
fi
