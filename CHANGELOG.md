# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.5.1] - 2026-12-15

The 0.5.0 tag exists, but its tests failed in CI and no package was published from it.

### Added

- Servers that ask for a password, a key passphrase or a verification code now work:
  vramtop shows the question in a window. Passwords and passphrases are kept in memory
  until the app quits and are never written to disk. Host key questions are still refused.

### Fixed

- A message ssh printed while logging in is no longer taken as the reason for a later
  disconnect.

## [0.4.0] - 2026-12-15

### Added

- Right-click a tab to edit, reconnect or remove its server. Server tabs also show a
  close button, which removes the server after asking.

### Changed

- The default refresh interval is 1 second, down from 2. An interval already saved in
  config.json is kept.
- The README screenshot is taken at twice the resolution.

## [0.3.0] - 2026-12-14

### Added

- The Add Server dialog has a button that lists every host found in the SSH config, and
  suggestions now match anywhere in the alias.
- Host aliases are also read from `~/.ssh/config.d/*`, `~/.ssh/conf.d/*` and
  `/etc/ssh/ssh_config.d/*.conf`.
- Quit in the menu.

### Changed

- Closing the window hides it and keeps the connections up. Starting vramtop again shows
  the window. Ctrl+Q or Quit in the menu ends the app.
- The tab summary goes away 0.1 s after the pointer leaves the tab bar, down from 0.4 s.
- The README is down to what the app is and how to install it.

## [0.2.0] - 2026-12-14

### Changed

- The app is now called vramtop: the command, the package, the application ID and the
  settings directory (`~/.config/vramtop`) all use the new name. It was released as
  tabtop 0.1.0.
- The tab summary appears as soon as the pointer is on a tab, stays while it rests
  there, and lingers briefly when the pointer leaves the tab bar.

### Fixed

- Settings are flushed to disk before they replace the old file, so a power cut cannot
  leave an empty config.json.
- The window size and last tab are also saved when the app is ended by a signal,
  for example at logout.

## [0.1.0] - 2026-12-14

### Added

- A Local tab and one tab per SSH server, all updating in the background.
- CPU usage in total and per core, memory, and per NVIDIA GPU the memory, utilisation,
  temperature and power draw.
- A list of the processes using GPU memory, in a fixed order so rows do not jump.
- Hosts with many cores fold to the first 16, with a Show all button.
- The window shrinks down to 360 px wide by hiding the less important columns; CPU,
  memory and GPU rows always stay visible.
- Tab tooltips with a summary of the server's CPU, memory and GPUs.
- Connection state on every tab, and a connection problem screen with automatic
  reconnection for network errors.
- Add, edit and remove servers without restarting, with suggestions from the SSH
  configuration and a Test Connection button.
- Keyboard shortcuts for switching tabs, adding and editing servers and reconnecting.
- Preferences: start at login, refresh interval and the number of cores shown.
- The window size, the last tab and expanded core lists are remembered.
- `vramtop --dump` prints a sample as JSON.
- A `.deb` package for Ubuntu 22.04 and later.

[0.5.1]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v0.5.1
[0.4.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v0.4.0
[0.3.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v0.3.0
[0.2.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v0.2.0
[0.1.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v0.1.0
