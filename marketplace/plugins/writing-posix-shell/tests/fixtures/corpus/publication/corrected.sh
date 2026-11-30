#!/bin/sh
set -eu
umask 077
trap 'rm -f ./stage' 0
printf '%s\n' payload >./stage
chmod 644 ./stage
mv ./stage ./published
