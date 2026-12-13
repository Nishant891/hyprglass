#!/usr/bin/env bash
set -euo pipefail
base=$(cd -- "$(dirname -- "$0")/../.." && pwd)
runtime=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
style="$runtime/hypr-launcher.css"
# wofi reads its style as text, so an @import has no file to resolve against:
# put the wallpaper palette in front of the style instead.
[[ -f "$base/data/theme/colors.css" ]] || "$base/bin/hypr-glass" theme --ensure >/dev/null
umask 077
{ cat "$base/data/theme/colors.css"; grep -v '^@import' "$base/hyprglass/launcher/style.css"; } >"$style.$$"
mv -f -- "$style.$$" "$style"
exec wofi --conf "$base/hyprglass/launcher/config" --style "$style" \
    --term "${HYPR_TERMINAL:-ghostty}" --show drun
