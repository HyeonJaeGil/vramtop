# vramtop

CPU, memory and NVIDIA GPU monitor for your PC and SSH servers, one tab per
machine.

![vramtop showing a server with four GPUs](docs/screenshot.png)

Runs on Ubuntu 22.04 and later. It uses your system `ssh` with key or
`ssh-agent` login only: if `ssh host` works in a terminal without asking
for anything, it works here. GPU stats come from `nvidia-smi`. vramtop is
read-only and installs nothing on the servers.

## Install

Download the `.deb` from [Releases](https://github.com/HyeonJaeGil/vramtop/releases)
and install it:

```sh
sudo apt install ./vramtop_0.3.0_all.deb
```

Open vramtop and click `+` to add a server. `Host` aliases from your SSH
config show up as suggestions.

Closing the window hides it and keeps vramtop running. Launch it again to
show the window. Use `Ctrl+Q` or Quit in the menu to exit.

## License

[MIT](LICENSE)
