# tabtop

CPU, memory, GPU and VRAM usage of this PC and your SSH servers, one tab per
machine. A GTK app for Ubuntu 22.04 and later. Nothing is installed on the
servers.

Work in progress. See [SPEC.md](SPEC.md).

## Development

```
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 python3-pytest
python3 -m tabtop        # run from the checkout
make lint test
```

## License

MIT
