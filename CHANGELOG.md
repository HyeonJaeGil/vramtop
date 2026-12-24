# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.4.0] - 2026-12-24

### Added

- A Window opacity slider in Preferences, from 30 to 100 percent, that makes the whole
  window translucent. It needs a compositing window manager.
- One-click update: vramtop installed from the .deb looks for a new release on GitHub
  at start and once a day. When there is one, an Update button appears in the header
  bar and an "Update to X.Y.Z" item in the top bar menu; it shows the release notes,
  installs the new .deb after asking for your password, and offers to restart.
  "Check for updates" in Preferences turns this off.

## [1.3.0] - 2026-12-15

### Added

- An icon in the top bar while vramtop runs, with Show vramtop, Preferences and Quit.
  It needs a tray host, such as Ubuntu's AppIndicator extension; without one nothing
  changes.

## [1.2.0] - 2026-12-15

### Changed

- A wrong password is asked for again until it is right or the prompt is cancelled;
  ssh's limit of three tries per connection no longer shows as an error. Cancel stops
  asking, and Reconnect on the tab asks again.
- The password prompt has only Cancel and Connect: removing a server belongs to the
  tab's close button and Preferences.

### Fixed

- A dropped connection after a successful login is no longer mistaken for a refused
  password, which cleared the remembered one.
- Retrying after a wrong password no longer asks the keyring again, so a locked keyring
  does not prompt to unlock on every retry.

## [1.1.0] - 2026-12-15

### Added

- "Remember in the keyring" option on the password prompt: the password is kept in the
  desktop keyring (libsecret) once the login works, and used after a restart. Cleared
  when the server rejects it or is removed. Key passphrases and one-time passwords are
  never stored; use `ssh-agent` or an SSH key for those.
- Remove Server button on the password prompt.

### Fixed

- Cancel on the password prompt now ends that server's login instead of the prompt
  coming straight back.
- A wrong password entered three times now stops with an authentication error instead
  of being retried forever: ssh's "Permission denied" was lost to endless empty reads
  once ssh had exited.

## [1.0.1] - 2026-12-15

### Fixed

- Window drags no longer stutter on X11 with the NVIDIA driver: the app now defaults to
  GTK's Cairo renderer (`GSK_RENDERER=cairo`); set `GSK_RENDERER` to override.

## [1.0.0] - 2026-12-15

Initial public release.

### Added

- Local tab and one tab per SSH server, all updating continuously in the background.
- Live CPU usage (total and per core), system memory, and per-GPU VRAM, utilisation,
  temperature, power draw, and GPU process list for NVIDIA GPUs.
- Fixed GPU-then-PID process ordering so rows stay steady while values update, plus
  automatic core folding with a Show all toggle on high-core hosts.
- Responsive layout down to 360 px wide that hides secondary columns while keeping CPU,
  memory, and GPU rows visible.
- Instant tab hover summaries, connection status icons, automatic backoff reconnection
  for network errors, and right-click tab actions (edit, reconnect, remove).
- Add, edit, and remove servers without restarting, with SSH config alias suggestions
  (including `~/.ssh/config.d/*`, `~/.ssh/conf.d/*`, and `/etc/ssh/ssh_config.d/*.conf`)
  and a Test Connection probe.
- Support for SSH key, `ssh-agent`, password, key passphrase, and 2FA/verification code
  prompts; passwords and passphrases stay in memory only until quit, and host key prompts
  are refused.
- Close-to-background behaviour (re-launching presents the existing window; `Ctrl+Q` or
  Quit in the menu exits), saved window size/tab/core expansion, and Preferences for
  autostart, refresh interval, and visible core count.
- `vramtop --dump [--host NAME]` CLI mode outputting a sample as JSON.
- `.deb` package for Ubuntu 22.04 and newer.

[1.4.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v1.4.0
[1.3.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v1.3.0
[1.2.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v1.2.0
[1.1.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v1.1.0
[1.0.1]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v1.0.1
[1.0.0]: https://github.com/HyeonJaeGil/vramtop/releases/tag/v1.0.0
