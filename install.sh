#!/bin/sh
set -e
dir=$(cd "$(dirname "$0")" && pwd)
ln -sf "$dir/movie.py" /usr/local/bin/movie
ln -sf "$dir/movie.py" /usr/local/bin/plundr
