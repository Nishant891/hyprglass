# Release notes

## 2.0.0 (2026-12-13)

Hypr glass is redesigned around one design system, after the principles Apple set
out at WWDC25: continuous corners, shapes nested concentrically, and one spacing
scale. Its colours now come from your wallpaper. A new GTK 4 shell draws the bar's
centre, popups, menus and wallpaper picker.

### Colours

- The whole desktop takes a Material You palette from the wallpaper you choose: the
  bar, sidebar, popups, Wi-Fi and Bluetooth menus, launcher, notifications and
  window borders. It used to be a fixed violet.
- `hypr-glass theme` rebuilds the palette from the current wallpaper.
  `hypr-glass theme IMAGE` tries an image's palette without changing the wallpaper.
- Popups, menus, the sidebar, the launcher and notifications are opaque, so text
  behind them no longer shows through. The bar keeps its frosted glass.

### Shapes and spacing

- Every surface follows one scale. Containers have 18 px continuous corners and
  8 px padding, so anything inside them is concentric at 10 px. The bar, windows,
  popups and screen edges sit 6 px apart.
- Window corners use a superellipse (rounding 26, power 3), the same curve the shell
  draws. They used to be 16 px circular corners.
- Glass no longer has dark, stepped edges. Blur now skips the anti-aliased corner
  pixels it used to smear into a fringe.

### Bar

- The centre has one icon per window on the current workspace. Point at an icon to
  see the app's name; click it to switch to that window.
- Workspaces are lettered A, B, C. Point at a letter to see the workspace's number.
  The active one is a concentric 6 px indicator inside a 10 px pill.
- Waybar's icons are SVGs that stay sharp at any scale. Wi-Fi and battery icons
  show their level. They used to be font glyphs.
- The clock shows 12-hour time with AM/PM.
- The power button opens a Lock and Reboot popup from its pill, on the window line.
  It used to be a plain GTK menu.

### Sidebar

- The notification sidebar has continuous corners and a 6 px gap on every side.
  Its content sits 8 px inside the card, and it fades in. It used to slide in
  against the screen edge.
- Todo is simpler: no title, no + button and no "No tasks today" line. Type a task,
  then press Enter or the arrow that slides in.

### Wi-Fi and Bluetooth

- The menus are native cards from the shell instead of rofi. They open under the
  status pill on every monitor, with rows concentric with the card.
- The card stays open while it scans, switches power or joins a network. It dims,
  shows a spinner and what it is doing, then updates the list in place. Escape or a
  click outside closes it.

### Launcher and notifications

- The launcher has a background again and follows the palette. wofi could not
  resolve the palette import, which left it transparent.
- Pop-up notifications are opaque 18 px cards with 12 px buttons, so the
  screenshot's Copy button is rounded like its card.

### Wallpaper picker

- Cards are scaled on the GPU and move on springs, so touchpad scrolling is smooth.
- Choosing a wallpaper zooms it to cover the screen, bar included. The wallpaper,
  palette, bar, sidebar and borders all change out of sight, then the picker fades
  out and everything appears together, about 0.75 s after Enter. The bar used to
  stay visible and change colour after the wallpaper did.

### Removed

- The local AI chat window (Super+B and the star button). Ollama is still started at
  login when it is installed, for companion tools.
- rofi is no longer used or installed.

### Upgrading an existing install

Run these from your checkout, then log out and back in:

```sh
git pull
./install.sh
```

- Setup installs `python-pillow`, which builds the palette, and rebuilds the SwayNC
  sidebar.
- The shell's service moved from `hyprglass/assistant/` to `hyprglass/shell/`, and
  setup links `hypr-widgets.service` to the new path. Until you run setup, that
  link points to a file that no longer exists.
- You can uninstall rofi if nothing else uses it.
