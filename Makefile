# pyproject.toml is the only place the version is written down.
VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p; T; q' pyproject.toml)
MAINTAINER := HyeonJaeGil <HyeonJaeGil@users.noreply.github.com>

.PHONY: lint test deb deb-docker clean

lint:
	ruff check .
	ruff format --check .

test:
	python3 -m pytest -q

# Generated, so the Debian version cannot drift from pyproject.toml.
debian/changelog: pyproject.toml
	printf 'vramtop (%s) unstable; urgency=medium\n\n  * See CHANGELOG.md.\n\n -- %s  %s\n' \
		"$(VERSION)" "$(MAINTAINER)" "$$(date -R)" > $@

# Needs: debhelper dh-python python3. Build on Ubuntu 22.04, the oldest supported release.
deb: debian/changelog
	dpkg-buildpackage -us -uc -b -d
	mkdir -p dist
	mv ../vramtop_$(VERSION)_all.deb dist/
	rm -f ../vramtop_$(VERSION)_*.buildinfo ../vramtop_$(VERSION)_*.changes

# The same build inside an ubuntu:22.04 container, for hosts without the build tools.
deb-docker:
	mkdir -p dist
	git archive --format=tar --prefix=vramtop/ HEAD | docker run --rm -i \
		-e DEBIAN_FRONTEND=noninteractive -v "$(CURDIR)/dist:/out" ubuntu:22.04 sh -ec '\
		apt-get update -q && \
		apt-get install -qy --no-install-recommends make debhelper dh-python python3 >/dev/null && \
		tar -x -C /tmp && cd /tmp/vramtop && make deb && cp dist/*.deb /out/'

clean:
	rm -rf dist debian/changelog debian/vramtop debian/.debhelper debian/files \
		debian/*.substvars debian/*.debhelper debian/debhelper-build-stamp
