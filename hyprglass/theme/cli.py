#!/usr/bin/env python3
"""hypr-glass theme [IMAGE | --ensure]: colour the desktop after a wallpaper.

Without an argument the most recently chosen wallpaper is used. --ensure only
writes a palette when none exists, for startup and installation.
"""
from pathlib import Path
import sys

from hyprglass import theme
from hyprglass.wallpapers.state import saved_wallpapers


def current_wallpaper():
    saved = saved_wallpapers()
    return list(saved.values())[-1] if saved else None


def main(arguments):
    if arguments == ['--ensure']:
        theme.ensure(current_wallpaper())
        return 0
    image = Path(arguments[0]).expanduser() if arguments else current_wallpaper()
    if image is None or not Path(image).is_file():
        print('No wallpaper to take colours from.', file=sys.stderr)
        return 1
    colours = theme.apply(image)
    print(f'Theme from {Path(image).name}: primary {colours["primary"]}, surface {colours["surface"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
