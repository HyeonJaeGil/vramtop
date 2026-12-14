# vramtop

A simple GPU monitor that watches all your machines from one window.

<img src="docs/screenshot.png" alt="vramtop showing a server with four GPUs" width="720">

- vramtop operates on Ubuntu 22.04 and newer versions.
- vramtop uses the `ssh` program on your computer.
- vramtop connects only with an SSH key or `ssh-agent`. It does not accept
  passwords or other prompts.
- If `ssh <host>` connects in a terminal without a prompt, vramtop can connect.
- vramtop runs `nvidia-smi` on each machine to get the GPU data. Therefore, it
  shows only NVIDIA GPUs.
- vramtop only reads data. It does not install software on the servers.

## Install

Download the `.deb` from [Releases](https://github.com/HyeonJaeGil/vramtop/releases)
and install it:

```sh
sudo apt install ./vramtop_0.4.0_all.deb
```

Open vramtop and click `+` to add a server. `Host` aliases from your SSH
config show up as suggestions. Right-click a tab to edit or remove it.

Closing the window hides it and keeps vramtop running. Launch it again to
show the window. Use `Ctrl+Q` or Quit in the menu to exit.
