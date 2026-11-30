#!/bin/sh
set -eu
umask 077
printf '%s\n' payload > ./stage
mv ./stage ./published
