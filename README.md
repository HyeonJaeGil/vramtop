# vramtop

A simple GPU monitor that watches all your machines from one window.

<img src="docs/screenshot.png" alt="vramtop showing a server with four GPUs" width="720">

- vramtop operates on Ubuntu 22.04 and newer versions.
- vramtop uses the `ssh` program on your computer.
- You can connect to a server with an SSH key, `ssh-agent`, a password, or a
  2FA code.
- vramtop stores a password or passphrase only when you tick "Remember", and
  then only in the system keyring. An SSH key (`ssh-copy-id user@server`) is
  better still: vramtop then never asks.
- vramtop runs `nvidia-smi` on each machine to get the GPU data. Therefore, it
  shows only NVIDIA GPUs.
- vramtop only reads data. It does not install software on the servers.

## Install

Download [vramtop.deb](https://github.com/HyeonJaeGil/vramtop/releases/latest/download/vramtop.deb)
and install it:

```sh
sudo apt install ./vramtop.deb
```

Open vramtop and click `+` to add a server. `Host` aliases from your SSH
config show up as suggestions. Right-click a tab to edit or remove it.

Closing the window hides it and keeps vramtop running. Launch it again to
show the window, or use the vramtop icon in the top bar. Use `Ctrl+Q` or Quit in
the menu to exit.

vramtop looks for a new version once a day and shows an Update button when
there is one. Clicking it installs the update; you can turn the check off in
Preferences.
