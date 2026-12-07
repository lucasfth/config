#!/bin/sh
set -eu
root=/mnt/SDCARD/.tmp_update
lib=$root/lib/parasyte/python2.7
export PYTHONPATH=$lib:$lib/lib-dynload:$lib/site-packages
export LD_LIBRARY_PATH=/lib:/config/lib:/customer/lib:$root/lib:$root/lib/parasyte
exec "$root/bin/parasyte/python" -B "$(dirname "$0")/pocket.py" "$@"
