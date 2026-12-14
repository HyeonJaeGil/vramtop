# vramtop

CPU, memory, GPU and VRAM usage of this PC and your SSH servers, one tab per
machine. A GTK app for Ubuntu 22.04 and later, in the plain text-and-bars
style of htop and nvidia-smi. Nothing is installed on the servers.

![vramtop showing a server with four GPUs](docs/screenshot.png)

- **Local** tab plus one tab per SSH server; every tab keeps updating in the
  background, so switching shows current values at once
- CPU total and per core, memory, and per NVIDIA GPU: memory, utilisation,
  temperature and power, plus the processes using GPU memory
- Hover a tab to see that server's summary without switching to it
- Uses the system `ssh`: your `~/.ssh/config`, agent, ProxyJump and
  known_hosts work exactly as in a terminal
- Read-only: vramtop never changes anything on a server

## Install

Download `vramtop_<version>_all.deb` from the
[Releases](https://github.com/HyeonJaeGil/vramtop/releases) page, then:

```
sudo apt install ./vramtop_0.2.0_all.deb
```

Open **vramtop** from the application list. To remove it again:
`sudo apt remove vramtop` (your settings are kept).

Requirements: Ubuntu 22.04 or later. Servers need Linux and nothing else;
GPUs are shown where `nvidia-smi` exists (NVIDIA only).

## Adding a server

1. Press `Ctrl+N` or the `+` button.
2. Type the **SSH target**: a `Host` alias from your SSH config (suggested as
   you type) or `user@host`. Name, port and key file are optional.
3. **Test Connection** tries it for real and tells you how many GPUs it found.
4. **Add**. The tab appears straight away.

Servers are edited with `Ctrl+E` and removed in Preferences (`Ctrl+,`).

The one rule: **if `ssh name` works in a terminal without asking for a
password, it works in vramtop.** Password login is not supported.

### Setting up key login

```
ssh-keygen -t ed25519            # once, if you have no key yet
ssh-copy-id user@host            # asks for the password one last time
ssh user@host                    # must now log in without a password
```

If your key has a passphrase, it has to be loaded in the agent (`ssh-add`);
the GNOME keyring does this for you after the first unlock. An alias in
`~/.ssh/config` keeps things short:

```
Host gpu-box
    HostName 10.0.0.12
    User me
    Port 2222
```

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+→`, `Ctrl+←` | Next, previous tab (wraps around) |
| `Ctrl+PageDown`, `Ctrl+PageUp` | Next, previous tab |
| `Ctrl+1` … `Ctrl+9` | Go to tab n |
| `Ctrl+N` | Add server |
| `Ctrl+E` | Edit the current server |
| `Ctrl+R` | Reconnect the current tab now |
| `Ctrl+,` | Preferences |
| `Ctrl+?` | Shortcut list |
| `Ctrl+Q` | Quit |

The tab-switching shortcuts can be changed in `~/.config/vramtop/config.json`
(`shortcuts.next_tab`, `shortcuts.prev_tab`).

## When a server does not connect

The tab shows what `ssh` said and what vramtop is doing about it. Other tabs
keep updating.

| Message | Meaning |
| --- | --- |
| `Retrying in Ns` | Network problem. Retries by itself, at most every 60 s. |
| `Not retrying. Check that ssh … works …` | Key login failed. Fix it in a terminal, then `Ctrl+R`. Repeated attempts could get you banned by fail2ban. |
| `Not retrying. Run ssh … once to verify the host key.` | New or changed host key. vramtop never accepts one for you. |
| `This server is not supported (no /proc).` | Not a Linux host. |

## Command line

```
vramtop                      # open the window
vramtop --dump               # one sample of this computer as JSON
vramtop --dump --host NAME   # one sample of a configured server
vramtop --version
```

## Files

| Path | Content |
| --- | --- |
| `~/.config/vramtop/config.json` | Servers, refresh interval, cores shown, shortcuts |
| `~/.local/state/vramtop/state.json` | Window size, last tab, per-host core expansion |
| `~/.config/autostart/io.github.HyeonJaeGil.vramtop.desktop` | Exists while *Start at login* is on |

No passwords, passphrases or key contents are stored; key files are stored
as paths only.

## Development

```
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 python3-pytest
python3 -m vramtop           # run from the checkout
make lint test              # ruff and pytest
make deb                    # needs debhelper dh-python; writes dist/vramtop_<version>_all.deb
make deb-docker             # the same build inside an ubuntu:22.04 container
```

The code targets what Ubuntu 22.04 ships: Python 3.10, GTK 4.6 and
libadwaita 1.1. [SPEC.md](SPEC.md) (in Korean) is the specification the app
was built from.

## License

[MIT](LICENSE)
