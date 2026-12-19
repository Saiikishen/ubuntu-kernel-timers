#!/bin/bash
# Read a launcher completely before booting. A long-running Bash process can
# otherwise read a newer remainder of its script while the VM is still up.
set -eu
script=${1:?launcher path}
shift
exec bash -c "$(<"$script")" "$script" "$@"
