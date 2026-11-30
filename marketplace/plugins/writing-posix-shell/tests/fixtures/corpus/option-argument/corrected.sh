#!/bin/sh
set -eu
path=$1
case $path in /* | ./* | ../*) ;; *) path=./$path ;; esac
cat "$path" >./published
cat ./published
