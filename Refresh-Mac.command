#!/bin/bash
set -eu
exec /bin/bash "$(dirname "$0")/Start-Mac.command" --refresh "$@"
