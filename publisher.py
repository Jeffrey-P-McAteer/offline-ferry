#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "ziglang==0.17.1",         # C compiler + linker for every target
#   "cargo-zigbuild==0.25.1",  # makes cargo use zig as the cross linker
#   "pillow>=11",              # icon + DMG background rendering
#   "resvg-py==0.5.0",         # SVG icons
#   "ds-store==1.3.4",         # Finder window layout for the DMG
#   "mac-alias==2.2.4",        # Finder background reference for the DMG
#   "pycdlib==1.23.0",         # only for dmg_filesystem = "udf"
# ]
# ///
"""
Build and package the ferry workspace for Linux, macOS and Windows, from Linux.

    ferry-linux    ->  dist/ferry-<ver>-linux-<arch>.tar.gz     ELF binary, .desktop, icon
    ferry-windows  ->  dist/ferry-<ver>-windows-<arch>.zip      .exe with icon + version info
    ferry-macos    ->  dist/ferry-<ver>-macos-universal.dmg     signed .app, Applications link

Usage:
    ./publisher.py                          # everything in Config.targets
    ./publisher.py windows macos            # by OS
    ./publisher.py linux-aarch64            # by exact target
    ./publisher.py --dmg-preview dmg.png    # draw the DMG window, without building
    ./publisher.py --version 2.0.0 --icon art/icon.svg --author "Me"

Needs only `uv` and a Rust toolchain (rustup recommended), plus the development
packages of any system libraries that ferry-linux links (GTK, ...). Everything else is
installed by uv, plus one checksum-pinned download (rcodesign, for macOS signing).

Edit Config below; every scalar or list field is also a --flag.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import platform
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import unicodedata
import urllib.request
import uuid
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path


# ==============================================================================
# CONFIGURATION
# ==============================================================================
# Relative paths are resolved against the workspace root.
# "None = Cargo.toml" fields are read from the platform's own package.

@dataclass
class Config:
    # -- project ---------------------------------------------------------------
    workspace: str | None = None        # None = this script's folder or a parent, else the cwd
    linux_package: str = "ferry-linux"
    macos_package: str = "ferry-macos"
    windows_package: str = "ferry-windows"
    out_dir: str = "dist"
    # Also available: macos-x86_64, macos-aarch64 (single-architecture DMGs)
    targets: tuple[str, ...] = (
        "linux-x86_64", "linux-aarch64",
        "windows-x86_64", "windows-aarch64",
        "macos-universal",
    )

    # -- identity --------------------------------------------------------------
    app_name: str = "Offline-Ferry"             # shown to users: Ferry.app, DMG title, .desktop Name
    exe_name: str = "ferry"             # shipped executable: ferry, ferry.exe
    bundle_id: str = "com.jmcateer.ferry"  # reverse-DNS, must stay stable
    version: str | None = None          # None = Cargo.toml
    author: str | None = None           # None = Cargo.toml authors[0]
    description: str | None = None      # None = Cargo.toml
    homepage: str | None = None         # None = Cargo.toml homepage or repository
    copyright: str | None = None        # None = "Copyright (c) <year> <author>"
    extra_files: tuple[str, ...] = ("readme.md", "license.txt")  # globs; ignored if absent

    # -- icons (.png .svg .jpg .ico .icns; square, 1024px+ or SVG is ideal) ----
    icon: str | None = "graphics/icon.png"         # e.g. "assets/icon.svg"
    icon_linux: str | None = None                  # per-OS overrides; None = icon
    icon_macos: str | None = None
    icon_windows: str | None = None

    # -- cargo -----------------------------------------------------------------
    profile: str = "release"
    cargo_args: tuple[str, ...] = ()    # e.g. ("--locked", "--features=foo")
    # Replaces $RUSTFLAGS and every `rustflags` in cargo config files: settings such as
    # target-cpu=native suit only this machine, and break or cripple released binaries.
    rustflags: tuple[str, ...] = ()

    # -- linux -----------------------------------------------------------------
    linux_glibc: str = "2.28"           # oldest glibc to support (2.28 = Debian 10, RHEL 8)
    linux_use_zig: bool = True          # False = system linker: host arch and host glibc only
    # System libraries (GTK etc.) are found through the crates' own metadata. If the linker
    # still cannot find one, add its pkg-config name here, e.g. ("alsa", "libudev").
    linux_pkg_config: tuple[str, ...] = ()
    linux_categories: str = "Utility;"  # freedesktop.org menu categories
    linux_terminal: bool = False        # True for command-line programs

    # -- windows ---------------------------------------------------------------
    # Turn this off if ferry-windows embeds its own (winresource, embed-resource, ...).
    # To hide the console window, put #![windows_subsystem = "windows"] in main.rs.
    windows_resources: bool = True      # icon + version info + manifest

    # -- macos -----------------------------------------------------------------
    macos_min_version: str = "11.0"
    macos_category: str = "public.app-category.utilities"
    macos_plist: dict = field(default_factory=dict)  # extra Info.plist keys, merged last
    # A MacOSX*.sdk folder, or a path/URL to a tar archive of one. Only needed when
    # ferry-macos uses Apple frameworks (AppKit, Security, Metal...). $SDKROOT works too.
    macos_sdk: str | None = None
    macos_sdk_sha256: str | None = None # recommended when macos_sdk is a URL
    macos_entitlements: str | None = None
    # With no certificate the app is ad-hoc signed: it runs, but users must approve it
    # in System Settings > Privacy & Security after downloading it.
    macos_sign_p12: str | None = None   # "Developer ID Application" certificate
    macos_sign_p12_password_file: str | None = None
    macos_notary_key: str | None = None # JSON from `rcodesign encode-app-store-connect-api-key`

    # -- dmg window ------------------------------------------------------------
    # Sizes and positions are in points, measured from the top left of the window's
    # content; a position is the CENTRE of an icon. Check with --dmg-preview FILE.png.
    dmg_background: str | None = None   # any image, e.g. "assets/dmg.png"; None = plain white
    dmg_background_hidpi: bool = False  # True = also embed a 2x copy, for Retina screens;
                                        # supply the image at twice the window size
    dmg_window_size: tuple[int, ...] | None = None  # None = the background's size, else 640,400;
                                        # if set, the background is scaled and cropped to fill it
    dmg_window_pos: tuple[int, ...] = (200, 120)
    dmg_icon_size: int = 128            # 16-512. Finder has one size for all icons in a window
    dmg_text_size: int = 14             # 10-16
    # Name -> centre. "{app}" is the .app. On the command line: --dmg-icon NAME:X:Y
    dmg_icons: dict = field(default_factory=lambda: {
        "{app}": (170, 190),
        "Applications": (470, 190),
    })
    dmg_files: tuple[str, ...] = ()     # more files or folders to show in the window; ones
                                        # not in dmg_icons are placed in a row underneath
    # "hfs+" is what Apple's own tools produce for a DMG like this: compressed, exact file
    # modes, volume icon. "udf" is an uncompressed alternative, should HFS+ ever not mount.
    dmg_filesystem: str = "hfs+"


# ==============================================================================
# Targets and pinned tools
# ==============================================================================

TARGETS: dict[str, tuple[str, ...]] = {
    "linux-x86_64":    ("x86_64-unknown-linux-gnu",),
    "linux-aarch64":   ("aarch64-unknown-linux-gnu",),
    "windows-x86_64":  ("x86_64-pc-windows-gnu",),
    "windows-aarch64": ("aarch64-pc-windows-gnullvm",),
    "macos-universal": ("x86_64-apple-darwin", "aarch64-apple-darwin"),
    "macos-x86_64":    ("x86_64-apple-darwin",),
    "macos-aarch64":   ("aarch64-apple-darwin",),
}

RCODESIGN_VERSION = "0.29.0"
RCODESIGN_SHA256 = {
    "x86_64":  "dbe85cedd8ee4217b64e9a0e4c2aef92ab8bcaaa41f20bde99781ff02e600002",
    "aarch64": "4af92c87ddf52f5f2d1258a3b4e56c7dcb8f1b2468df744976c5f139e031961f",
}

CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ferry-publisher"
NOW = int(os.environ.get("SOURCE_DATE_EPOCH") or time.time())


class PublishError(Exception):
    """A problem to show the user without a traceback."""


def log(msg: str) -> None:
    print(f"  {msg}", flush=True)


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([str(c) for c in cmd], check=True, **kw)
    except FileNotFoundError:
        raise PublishError(f"command not found: {cmd[0]}")
    except subprocess.CalledProcessError as e:
        output = "".join(s for s in (e.stdout, e.stderr) if isinstance(s, str)).strip()
        raise PublishError(f"{Path(str(cmd[0])).name} {cmd[1]} failed (exit {e.returncode})"
                           + (f"\n{output}" if output else ""))


def download(url: str, sha256: str | None) -> Path:
    """Fetch a URL into the cache, verifying its checksum if one is given."""
    dest = CACHE / f"{hashlib.sha256(url.encode()).hexdigest()[:12]}-{url.rsplit('/', 1)[-1]}"
    if not dest.exists():
        log(f"downloading {url}")
        CACHE.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        try:
            with urllib.request.urlopen(url) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f)
        except OSError as e:
            raise PublishError(f"download failed: {url}: {e}")
        part.rename(dest)
    if sha256:
        with open(dest, "rb") as f:
            actual = hashlib.file_digest(f, "sha256").hexdigest()
        if actual != sha256.lower():
            dest.unlink()
            raise PublishError(f"checksum mismatch for {url}\n  expected {sha256}\n  got      {actual}")
    return dest


def extract_cached(archive: Path) -> Path:
    """Unpack a tar archive next to itself in the cache, once."""
    st = archive.stat()
    key = hashlib.sha256(f"{archive.resolve()}:{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:12]
    dest = CACHE / f"extracted-{key}"
    if not dest.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=CACHE))
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="data")
        tmp.rename(dest)
    return dest


# ==============================================================================
# Building
# ==============================================================================

@dataclass
class App:
    """Config plus everything resolved from Cargo.toml for one package."""
    cfg: Config
    root: Path
    package: str
    binary: str
    version: str
    author: str
    description: str
    homepage: str
    copyright: str

    @property
    def version_numbers(self) -> list[int]:
        """[major, minor, patch] without any pre-release or build suffix."""
        nums = [int(n) for n in re.findall(r"\d+", re.split(r"[-+]", self.version)[0])]
        return (nums + [0, 0, 0])[:3]

    def path(self, value: str | None) -> Path | None:
        """Resolve a configured path, insisting that it exists."""
        if not value:
            return None
        p = self.root / Path(value).expanduser()
        if not p.exists():
            raise PublishError(f"configured file does not exist: {p}")
        return p

    def extras(self) -> list[Path]:
        return [p for g in self.cfg.extra_files for p in sorted(self.root.glob(g)) if p.is_file()]


def find_workspace(cfg: Config) -> Path:
    if cfg.workspace:
        root = Path(cfg.workspace).expanduser().resolve()
        if not (root / "Cargo.toml").is_file():
            raise PublishError(f"no Cargo.toml in {root}")
        return root
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents, Path.cwd()):
        toml = d / "Cargo.toml"
        if toml.is_file() and re.search(r"^\s*\[workspace\]", toml.read_text(), re.M):
            return d
    raise PublishError("no cargo workspace found; pass --workspace PATH")


def resolve_app(cfg: Config, root: Path, metadata: dict, os_name: str) -> App:
    package = getattr(cfg, f"{os_name}_package")
    pkg = next((p for p in metadata["packages"] if p["name"] == package), None)
    if not pkg:
        raise PublishError(f"package '{package}' is not in the workspace at {root}")
    bins = [t["name"] for t in pkg["targets"] if "bin" in t["kind"]]
    if package in bins:
        binary = package
    elif len(bins) == 1:
        binary = bins[0]
    else:
        raise PublishError(f"package '{package}' needs one binary, or one named after it; found {bins}")

    author = cfg.author or re.sub(r"\s*<.*?>", "", (pkg["authors"] or [""])[0])
    year = time.gmtime(NOW).tm_year
    return App(
        cfg, root, package, binary,
        version=cfg.version or pkg["version"],
        author=author,
        description=cfg.description or pkg["description"] or cfg.app_name,
        homepage=cfg.homepage or pkg["homepage"] or pkg["repository"] or "",
        copyright=cfg.copyright or f"Copyright (c) {year} {author}".strip(),
    )


def zig_path() -> Path:
    import ziglang
    return Path(ziglang.__file__).parent / "zig"


def install_rust_targets(triples: list[str], root: Path) -> None:
    if shutil.which("rustup"):
        # Run inside the workspace so that a rust-toolchain.toml is respected.
        run(["rustup", "target", "add", *triples], cwd=root, capture_output=True, text=True)
    else:
        log("rustup not found; assuming these Rust targets are installed: " + " ".join(triples))


def macos_sdk(app: App) -> Path | None:
    value = app.cfg.macos_sdk
    if not value:
        return Path(os.environ["SDKROOT"]) if os.environ.get("SDKROOT") else None
    path = download(value, app.cfg.macos_sdk_sha256) if "://" in value else app.path(value)
    if path.is_dir():
        return path.resolve()
    sdk = next((p for p in sorted(extract_cached(path).rglob("*.sdk")) if p.is_dir()), None)
    if not sdk:
        raise PublishError(f"no MacOSX*.sdk folder inside {path}")
    return sdk


def build_env(cfg: Config) -> dict[str, str]:
    """The environment for cargo, without compiler flags meant for local builds."""
    env = dict(os.environ)
    for name in ("CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "RUSTFLAGS"):
        env.pop(name, None)
        env.pop(f"TARGET_{name}", None)
    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(cfg.rustflags)  # outranks all cargo config
    return env


def report_ignored_flags(root: Path) -> None:
    ignored = [f"${n}" for n in ("RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "CFLAGS", "CXXFLAGS",
                                 "CPPFLAGS", "LDFLAGS") if os.environ.get(n)]
    home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    folders = dict.fromkeys([*(d / ".cargo" for d in (root, *root.parents)), home])
    for path in (f / name for f in folders for name in ("config.toml", "config")):
        if path.is_file() and re.search(r"^[^#\n]*rustflags", path.read_text(errors="replace"), re.M):
            ignored.append(f"rustflags in {path}")
    if ignored:
        log("not used for these builds: " + ", ".join(ignored) + " (see Config.rustflags)")


# -- Linux system libraries ----------------------------------------------------
# To link against libgtk-3.so the linker needs its name and symbol list, not its code.
# So the installed libraries are turned into empty stand-ins ("stubs") for the target.
# One machine can then link for any architecture, and the result does not depend on the
# build machine's glibc. Users' own copies of the real libraries are loaded at run time.

def pkg_config_names(app: App, triple: str) -> tuple[list[str], Path]:
    """pkg-config packages wanted by the crates in this build, and cargo's target folder."""
    meta = json.loads(run(["cargo", "metadata", "--format-version=1", "--filter-platform", triple],
                          cwd=app.root, stdout=subprocess.PIPE, text=True).stdout)
    packages = {p["id"]: p for p in meta["packages"]}
    links = {n["id"]: [d["pkg"] for d in n["deps"]] for n in meta["resolve"]["nodes"]}
    todo = [i for i, p in packages.items() if p["name"] == app.package]
    seen, names = set(todo), dict.fromkeys(app.cfg.linux_pkg_config)
    while todo:
        package = todo.pop()
        deps = (packages[package]["metadata"] or {}).get("system-deps") or {}
        for key, value in deps.items():
            names[value.get("name", key) if isinstance(value, dict) else key] = None
        new = [d for d in links[package] if d not in seen]
        seen.update(new)
        todo += new
    return list(names), Path(meta["target_directory"])


def shared_library_symbols(path: Path) -> tuple[str, dict[str, int | None]] | None:
    """(soname, {symbol: size of a data object, or None for a function}) of a 64-bit ELF file."""
    data = path.read_bytes()
    if data[:6] != b"\x7fELF\x02\x01":
        return None                         # e.g. a linker script
    table, = struct.unpack_from("<Q", data, 40)
    entry, count = struct.unpack_from("<HH", data, 58)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, table + i * entry) for i in range(count)]
    soname, symbols = path.name, {}

    def string(section, offset):
        start = sections[section][4] + offset
        return data[start:data.index(b"\0", start)].decode()

    for _, kind, _, _, offset, size, link, _, _, _ in sections:
        if kind == 6:                       # SHT_DYNAMIC
            for tag, value in struct.iter_unpack("<QQ", data[offset:offset + size]):
                if tag == 0:
                    break
                if tag == 14:               # DT_SONAME
                    soname = string(link, value)
        elif kind == 11:                    # SHT_DYNSYM
            for name, info, _, index, _, length in struct.iter_unpack("<IBBHQQ", data[offset:offset + size]):
                exported = info >> 4 in (1, 2, 10) and index not in (0, 0xFFF1)
                if exported and info & 15 in (0, 1, 2, 10):
                    symbols[string(link, name)] = length if info & 15 == 1 else None
    return soname, symbols


def make_link_stubs(app: App, triple: str) -> Path | None:
    """Create stand-ins for the system libraries this build links; return their folder."""
    names, target_dir = pkg_config_names(app, triple)
    if not names:
        return None
    if not shutil.which("pkg-config"):
        raise PublishError("ferry-linux links system libraries, so pkg-config must be installed")
    libs, folders, missing = {}, {}, []
    env = os.environ | {"PKG_CONFIG_ALLOW_SYSTEM_LIBS": "1"}
    for name in names:
        found = subprocess.run(["pkg-config", "--libs", name], env=env, capture_output=True, text=True)
        if found.returncode:
            missing.append(name)            # may be optional; if not, its crate will say so
        for flag in found.stdout.split():
            if flag.startswith("-l"):
                libs[flag[2:]] = None
            elif flag.startswith("-L"):
                folders[Path(flag[2:])] = None
    if missing:
        log("pkg-config does not know: " + ", ".join(missing) + " (development package not installed?)")
    folders |= dict.fromkeys(Path(d) for d in (
        "/usr/lib64", f"/usr/lib/{platform.machine()}-linux-gnu", "/usr/lib"))

    out = target_dir / "publisher-stubs" / triple
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for lib in libs:
        real = next((p for d in folders if (p := d / f"lib{lib}.so").is_file()), None)
        parsed = shared_library_symbols(real) if real else None
        # zig brings its own glibc, which must keep deciding the minimum glibc version.
        if not parsed or lib in ("c", "m", "dl", "rt", "util", "pthread", "gcc_s"):
            continue
        soname, symbols = parsed
        code, objects = [".text"], [".bss"]
        for symbol, size in symbols.items():
            if size is None:
                code.append(f'.globl "{symbol}"\n.type "{symbol}",%function\n"{symbol}":')
            else:
                objects.append(f'.globl "{symbol}"\n.type "{symbol}",%object\n.size "{symbol}",{size}\n'
                               f'.balign 16\n"{symbol}": .zero {max(size, 1)}')
        source = out / f"{lib}.s"
        source.write_text("\n".join([*code, ".byte 0", *objects,
                                     '.section .note.GNU-stack,"",%progbits', ""]))
        run([zig_path(), "cc", "-target", triple.replace("-unknown", ""), "-shared", "-nostdlib",
             f"-Wl,-soname,{soname}", "-o", out / f"lib{lib}.so", source], capture_output=True, text=True)
        made.append(lib)
    log(f"linking {len(made)} system libraries through stubs: {', '.join(made)}")
    return out


def cargo_build(app: App, triple: str, link_args: list[str] | tuple = ()) -> Path:
    """Compile the package's binary for one triple; return the executable's path."""
    cfg, env = app.cfg, build_env(app.cfg)
    env["CARGO_ZIGBUILD_ZIG_PATH"] = str(zig_path())
    tool = Path(sys.executable).parent / "cargo-zigbuild"
    cargo = [tool if tool.exists() else "cargo-zigbuild"]
    target, sdk = triple, None

    if "linux" in triple:
        if cfg.linux_use_zig:
            target = f"{triple}.{cfg.linux_glibc}"
            if stubs := make_link_stubs(app, triple):
                link_args = [*link_args, f"-L{stubs}"]
            # The .pc files describe this machine's libraries; the stubs make that fit.
            env.setdefault("PKG_CONFIG_ALLOW_CROSS", "1")
        else:
            cargo = ["cargo"]
    elif "apple" in triple:
        env["MACOSX_DEPLOYMENT_TARGET"] = cfg.macos_min_version
        sdk = macos_sdk(app)
        if sdk:
            env["SDKROOT"] = str(sdk)
        else:
            log("no macOS SDK configured; a warning about 'xcrun' below is harmless")

    cmd = [*cargo, "rustc", "--profile", cfg.profile, "--package", app.package,
           "--bin", app.binary, "--target", target,
           "--message-format=json-render-diagnostics", *cfg.cargo_args]
    if link_args:
        cmd += ["--", *(f"-Clink-arg={a}" for a in link_args)]

    log(f"compiling {app.package} for {triple}")
    proc = subprocess.run([str(c) for c in cmd], cwd=app.root, env=env,
                          stdout=subprocess.PIPE, text=True)
    if proc.returncode:
        hint = ""
        if "apple" in triple and not sdk:
            hint = ("\nIf the linker could not find a framework or library, ferry-macos needs Apple's "
                    "SDK:\nset macos_sdk in Config (or --macos-sdk / $SDKROOT).")
        elif "windows" in triple and link_args:
            hint = ("\nIf the linker reported duplicate resources, ferry-windows already embeds its "
                    "own:\nset windows_resources = False in Config.")
        elif "linux" in triple:
            hint = ("\nIf a system library or .pc file was not found, install its development package."
                    "\nIf it is installed, add its pkg-config name to linux_pkg_config in Config.")
        raise PublishError(f"cargo failed for {triple}{hint}")

    for line in reversed(proc.stdout.splitlines()):
        if not line.startswith("{"):
            continue
        msg = json.loads(line)
        if msg.get("executable") and msg["target"]["name"] == app.binary:
            return Path(msg["executable"])
    raise PublishError(f"cargo reported no executable for {triple}")


# ==============================================================================
# Icons
# ==============================================================================

def load_icon(path: Path):
    """Return render(size) -> square RGBA image, for any supported source."""
    from PIL import Image

    def fit(img, size):
        img = img.convert("RGBA")
        scale = size / max(img.size)
        img = img.resize([max(1, round(n * scale)) for n in img.size], Image.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2))
        return canvas

    if path.suffix.lower() == ".svg":
        import resvg_py
        # Re-rendered at each size, so small icons stay crisp.
        return lambda size: fit(Image.open(io.BytesIO(bytes(
            resvg_py.svg_to_bytes(svg_path=str(path), width=size)))), size)
    try:
        base = Image.open(path)
        base.load()
    except OSError as e:
        raise PublishError(f"cannot read icon {path}: {e} (use .png, .svg, .jpg, .ico or .icns)")
    return lambda size: fit(base, size)


def png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def make_ico(path: Path) -> bytes:
    if path.suffix.lower() == ".ico":
        return path.read_bytes()
    render = load_icon(path)
    images = [(s, png(render(s))) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
    offset = 6 + 16 * len(images)
    directory = struct.pack("<HHH", 0, 1, len(images))
    for size, data in images:
        directory += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return directory + b"".join(data for _, data in images)


def make_icns(path: Path) -> bytes:
    if path.suffix.lower() == ".icns":
        return path.read_bytes()
    render = load_icon(path)
    cache = {s: png(render(s)) for s in (32, 64, 128, 256, 512, 1024)}
    # 16@2x, 32@2x, 128, 128@2x, 256, 256@2x, 512, 512@2x
    kinds = ((b"ic11", 32), (b"ic12", 64), (b"ic07", 128), (b"ic13", 256),
             (b"ic08", 256), (b"ic14", 512), (b"ic09", 512), (b"ic10", 1024))
    body = b"".join(k + struct.pack(">I", len(cache[s]) + 8) + cache[s] for k, s in kinds)
    return b"icns" + struct.pack(">I", len(body) + 8) + body


def icon_for(app: App, os_name: str) -> Path | None:
    path = app.path(getattr(app.cfg, f"icon_{os_name}") or app.cfg.icon)
    if not path:
        log("no icon configured; using the system default")
    return path


# ==============================================================================
# Linux: .tar.gz
# ==============================================================================

def package_linux(app: App, stem: str, triples: tuple[str, ...], out: Path) -> Path:
    cfg = app.cfg
    exe = cargo_build(app, triples[0])
    files = [(cfg.exe_name, exe.read_bytes(), 0o755)]

    desktop = {"Type": "Application", "Name": cfg.app_name, "Comment": app.description,
               "Exec": cfg.exe_name, "Terminal": str(cfg.linux_terminal).lower(),
               "Categories": cfg.linux_categories}
    if icon := icon_for(app, "linux"):
        files.append((f"{cfg.bundle_id}.png", png(load_icon(icon)(512)), 0o644))
        desktop["Icon"] = cfg.bundle_id
    escape = lambda v: v.replace("\\", "\\\\").replace("\n", " ")
    text = "[Desktop Entry]\n" + "".join(f"{k}={escape(v)}\n" for k, v in desktop.items())
    files.append((f"{cfg.bundle_id}.desktop", text.encode(), 0o644))
    files += [(p.name, p.read_bytes(), 0o644) for p in app.extras()]

    dest = out / f"{stem}.tar.gz"
    with open(dest, "wb") as raw, \
         gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=NOW) as gz, \
         tarfile.open(fileobj=gz, mode="w") as tar:
        for name, data, mode in files:
            info = tarfile.TarInfo(f"{stem}/{name}")
            info.size, info.mode, info.mtime = len(data), mode, NOW
            tar.addfile(info, io.BytesIO(data))
    return dest


# ==============================================================================
# Windows: .zip
# ==============================================================================

WINDOWS_MANIFEST = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
    <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
  </requestedPrivileges></security></trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application>
    <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
  </application></compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
    <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
    <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
    <activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">UTF-8</activeCodePage>
  </windowsSettings></application>
  <dependency><dependentAssembly>
    <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0"
      processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/>
  </dependentAssembly></dependency>
</assembly>
"""


def windows_resource_object(app: App, triple: str, tmp: Path) -> Path:
    """Compile icon + VERSIONINFO + manifest into a COFF object the linker can take."""
    cfg = app.cfg
    numbers = ",".join(map(str, app.version_numbers + [0]))
    strings = {
        "CompanyName": app.author, "FileDescription": app.description,
        "FileVersion": app.version, "InternalName": cfg.exe_name,
        "LegalCopyright": app.copyright, "OriginalFilename": f"{cfg.exe_name}.exe",
        "ProductName": cfg.app_name, "ProductVersion": app.version, "Comments": app.homepage,
    }
    quote = lambda s: '"' + re.sub(r"\s+", " ", s).replace("\\", "\\\\").replace('"', '""') + '"'
    values = "\n".join(f'      VALUE "{k}", {quote(v)}' for k, v in strings.items() if v)
    rc = f"""1 VERSIONINFO
FILEVERSION {numbers}
PRODUCTVERSION {numbers}
FILEFLAGSMASK 0x3fL
FILEOS 0x40004L
FILETYPE 0x1L
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904b0"
    BEGIN
{values}
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
1 24 "app.manifest"
"""
    (tmp / "app.manifest").write_text(WINDOWS_MANIFEST, encoding="utf-8")
    if icon := icon_for(app, "windows"):
        (tmp / "app.ico").write_bytes(make_ico(icon))
        rc += '1 ICON "app.ico"\n'
    (tmp / "app.rc").write_text(rc, encoding="utf-8")
    arch = "arm64" if triple.startswith("aarch64") else "x64"
    # Relative names: rc would parse a leading "/" as an option.
    run([zig_path(), "rc", "/:output-format", "coff", "/:target", arch, "/c65001",
         "/fo", "app.o", "app.rc"], cwd=tmp, capture_output=True, text=True)
    return tmp / "app.o"


def package_windows(app: App, stem: str, triples: tuple[str, ...], out: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        link = [str(windows_resource_object(app, triples[0], Path(tmp)))] if app.cfg.windows_resources else []
        exe = cargo_build(app, triples[0], link).read_bytes()

    dest = out / f"{stem}.zip"
    date = max(time.gmtime(NOW)[:6], (1980, 1, 1, 0, 0, 0))
    with zipfile.ZipFile(dest, "w") as z:
        for name, data in [(f"{app.cfg.exe_name}.exe", exe)] + [(p.name, p.read_bytes()) for p in app.extras()]:
            info = zipfile.ZipInfo(name, date)
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, data, compresslevel=9)
    return dest


# ==============================================================================
# macOS: .app
# ==============================================================================

def make_universal(slices: list[bytes]) -> bytes:
    """Combine thin 64-bit Mach-O files into one fat binary (what `lipo` does)."""
    if len(slices) == 1:
        return slices[0]
    align = 14  # 2**14 = 16 KiB, the arm64 page size
    header, body = struct.pack(">II", 0xCAFEBABE, len(slices)), b""
    for data in slices:
        magic, cpu, subtype = struct.unpack("<III", data[:12])
        if magic != 0xFEEDFACF:
            raise PublishError("expected a 64-bit Mach-O executable")
        body += b"\0" * (-len(body) % (1 << align))
        header += struct.pack(">IIIII", cpu, subtype, (1 << align) + len(body), len(data), align)
        body += data
    return header.ljust(1 << align, b"\0") + body


def rcodesign() -> Path:
    found = shutil.which("rcodesign")
    if found:
        return Path(found)
    arch = platform.machine()
    if arch not in RCODESIGN_SHA256:
        raise PublishError(f"no pinned rcodesign for {arch}; run `cargo install apple-codesign`")
    name = f"apple-codesign-{RCODESIGN_VERSION}-{arch}-unknown-linux-musl"
    archive = download("https://github.com/indygreg/apple-platform-rs/releases/download/"
                       f"apple-codesign%2F{RCODESIGN_VERSION}/{name}.tar.gz", RCODESIGN_SHA256[arch])
    return extract_cached(archive) / name / "rcodesign"


def codesign(app: App, path: Path) -> None:
    cfg, cmd = app.cfg, [rcodesign(), "sign"]
    if cfg.macos_sign_p12:
        cmd += ["--p12-file", app.path(cfg.macos_sign_p12), "--for-notarization"]
        if cfg.macos_sign_p12_password_file:
            cmd += ["--p12-password-file", app.path(cfg.macos_sign_p12_password_file)]
    if cfg.macos_entitlements and path.is_dir():
        cmd += ["--entitlements-xml-file", app.path(cfg.macos_entitlements)]
    run([*cmd, path], capture_output=True, text=True)


def build_app_bundle(app: App, exe: bytes, icns: bytes | None, parent: Path) -> Path:
    cfg = app.cfg
    bundle = parent / f"{cfg.app_name}.app"
    macos, resources = bundle / "Contents/MacOS", bundle / "Contents/Resources"
    macos.mkdir(parents=True)
    resources.mkdir()
    (macos / cfg.exe_name).write_bytes(exe)
    (macos / cfg.exe_name).chmod(0o755)
    for p in app.extras():
        shutil.copyfile(p, resources / p.name)

    number = ".".join(map(str, app.version_numbers))
    plist = {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleDisplayName": cfg.app_name,
        "CFBundleExecutable": cfg.exe_name,
        "CFBundleIdentifier": cfg.bundle_id,
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": cfg.app_name,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": number,
        "CFBundleSupportedPlatforms": ["MacOSX"],
        "CFBundleVersion": number,
        "LSApplicationCategoryType": cfg.macos_category,
        "LSMinimumSystemVersion": cfg.macos_min_version,
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": app.copyright,
        "NSPrincipalClass": "NSApplication",
    }
    if icns:
        (resources / "AppIcon.icns").write_bytes(icns)
        plist["CFBundleIconFile"] = "AppIcon"
    (bundle / "Contents/Info.plist").write_bytes(plistlib.dumps(plist | cfg.macos_plist))
    (bundle / "Contents/PkgInfo").write_bytes(b"APPL????")
    return bundle


# ==============================================================================
# macOS: .dmg  (HFS+ volume -> GPT disk -> compressed UDIF, or plain UDF; no Apple tools)
# ==============================================================================
# Format references: Apple TN1150 (HFS+), and the byte layout hdiutil produces.

SECTOR, BLOCK = 512, 4096
HFS_EPOCH = 2082844800          # seconds from 1904-01-01 to 1970-01-01
ROOT_PARENT, ROOT = 1, 2        # reserved catalog node IDs
FIRST_USER_CNID = 16
DIR, FILE, DIR_THREAD, FILE_THREAD = 1, 2, 3, 4
FINDER_CUSTOM_ICON = 0x0400


@dataclass
class Node:
    kind: int                   # DIR or FILE
    cnid: int
    parent: int
    name: str
    mode: int
    data: bytes = b""
    finder: bytes = b"\0" * 16  # type/creator or folder flags
    children: int = 0


class Volume:
    """A file tree that becomes a disk image. add_*() return the item's HFS+ catalog ID."""

    def __init__(self, label: str):
        self.time = NOW + HFS_EPOCH
        self.label = label
        self.nodes = {ROOT: Node(DIR, ROOT, ROOT_PARENT, self._name(label), 0o40755)}
        self.next_cnid = FIRST_USER_CNID

    @staticmethod
    def _name(name: str) -> str:
        name = unicodedata.normalize("NFD", name).replace(":", "/")  # HFS+ swaps ':' and '/'
        if not 0 < len(name.encode("utf-16-be")) // 2 <= 255:
            raise PublishError(f"name not allowed on HFS+: {name!r}")
        return name

    def _add(self, kind, parent, name, mode, data=b"", finder=b"\0" * 16) -> int:
        cnid, self.next_cnid = self.next_cnid, self.next_cnid + 1
        self.nodes[cnid] = Node(kind, cnid, parent, self._name(name), mode, data, finder)
        self.nodes[parent].children += 1
        return cnid

    def add_dir(self, parent: int, name: str) -> int:
        return self._add(DIR, parent, name, 0o40755)

    def add_file(self, parent: int, name: str, data: bytes, executable=False, kind=b"") -> int:
        return self._add(FILE, parent, name, 0o100755 if executable else 0o100644, data,
                         kind.ljust(16, b"\0"))

    def add_symlink(self, parent: int, name: str, target: str) -> int:
        return self._add(FILE, parent, name, 0o120755, target.encode(), b"slnkrhap".ljust(16, b"\0"))

    def add_tree(self, parent: int, path: Path) -> int:
        if path.is_symlink():
            return self.add_symlink(parent, path.name, os.readlink(path))
        if path.is_file():
            return self.add_file(parent, path.name, path.read_bytes(), os.access(path, os.X_OK))
        cnid = self.add_dir(parent, path.name)
        for child in sorted(path.iterdir()):
            self.add_tree(cnid, child)
        return cnid

    def use_custom_icon(self) -> None:
        self.nodes[ROOT].finder = struct.pack(">8xH6x", FINDER_CUSTOM_ICON)

    # -- catalog records -------------------------------------------------------

    @staticmethod
    def _key(parent: int, name: str) -> bytes:
        raw = name.encode("utf-16-be")
        return struct.pack(">HIH", 6 + len(raw), parent, len(raw) // 2) + raw

    @staticmethod
    def _sort_key(key: bytes) -> tuple:
        """HFS+ order: parent ID, then case-folded UTF-16 units."""
        parent, length = struct.unpack_from(">IH", key, 2)
        units = struct.unpack_from(f">{length}H", key, 8)
        return parent, [ord(low) if len(low := chr(u).lower()) == 1 else u for u in units]

    @staticmethod
    def _fork(size: int, start: int, clump: int = 0) -> bytes:
        blocks = -(-size // BLOCK)
        return struct.pack(">QIIII56x", size, clump, blocks, start if blocks else 0, blocks)

    def _catalog(self, starts: dict[int, int]) -> bytes:
        records = []
        for n in self.nodes.values():
            is_file = n.kind == FILE
            record = struct.pack(">HHIIIIIII", n.kind, 0x0002 if is_file else 0,  # 2 = has thread
                                 n.children, n.cnid, *[self.time] * 4, 0)
            record += struct.pack(">IIBBHI", 0, 0, 0, 0, n.mode, 1 if is_file else 0)
            record += n.finder + b"\0" * 16 + struct.pack(">II", 0, 0)
            if is_file:
                record += self._fork(len(n.data), starts.get(n.cnid, 0)) + self._fork(0, 0)
            raw = n.name.encode("utf-16-be")
            thread = struct.pack(">HHIH", FILE_THREAD if is_file else DIR_THREAD, 0,
                                 n.parent, len(raw) // 2) + raw
            records += [(self._key(n.parent, n.name), record), (self._key(n.cnid, ""), thread)]
        records.sort(key=lambda r: self._sort_key(r[0]))
        return btree(records, max_key=516, compare=0xCF, attributes=0b110)

    # -- volume ----------------------------------------------------------------

    def build_hfs(self) -> bytes:
        # Blocks: 0 = boot + header, bitmap, extents tree, catalog, file data, last = backup header
        extents = btree([], max_key=10, compare=0, attributes=0b010)
        files = [n for n in self.nodes.values() if n.kind == FILE]
        blocks = lambda size: -(-size // BLOCK)
        catalog_blocks = blocks(len(self._catalog({})))  # its size does not depend on positions
        fixed = blocks(len(extents)) + catalog_blocks + sum(blocks(len(n.data)) for n in files) + 2
        bitmap_blocks = 1
        while (total := fixed + bitmap_blocks) > bitmap_blocks * BLOCK * 8:
            bitmap_blocks += 1

        extents_start = 1 + bitmap_blocks
        catalog_start = extents_start + blocks(len(extents))
        position, starts = catalog_start + catalog_blocks, {}
        for n in files:
            starts[n.cnid] = position
            position += blocks(len(n.data))
        catalog = self._catalog(starts)

        bitmap = bytearray(b"\xff" * (total // 8)).ljust(bitmap_blocks * BLOCK, b"\0")
        if total % 8:
            bitmap[total // 8] = 0xFF << (8 - total % 8) & 0xFF

        volume_id = hashlib.sha256(f"{self.label}:{self.time}".encode()).digest()[:8]
        header = struct.pack(
            ">2sHI4sIIIIIIIIIIIIIIIQ", b"H+", 4, 0x100, b"10.0", 0,
            self.time, self.time, 0, self.time,
            len(files), len(self.nodes) - len(files) - 1, BLOCK, total, 0, 0,
            65536, 65536, self.next_cnid, 1, 1)
        # Finder info: word 2 asks Finder to open the root folder on mount.
        header += struct.pack(">IIIIII", 0, 0, ROOT, 0, 0, 0) + volume_id
        header += self._fork(bitmap_blocks * BLOCK, 1, BLOCK)
        header += self._fork(len(extents), extents_start, BLOCK)
        header += self._fork(len(catalog), catalog_start, BLOCK)
        header += self._fork(0, 0) + self._fork(0, 0)
        assert len(header) == 512

        image = bytearray(total * BLOCK)
        def put(offset, data): image[offset:offset + len(data)] = data
        put(1024, header)
        put(BLOCK, bitmap)
        put(extents_start * BLOCK, extents)
        put(catalog_start * BLOCK, catalog)
        for n in files:
            put(starts[n.cnid] * BLOCK, n.data)
        put(len(image) - 1024, header)
        return bytes(image)


def btree(records: list[tuple[bytes, bytes]], max_key: int, compare: int, attributes: int) -> bytes:
    """Serialise sorted (key, value) records as an HFS+ B-tree with index levels."""

    def node(kind, height, prev, next_, items) -> bytes:
        body = struct.pack(">IIbBHH", next_, prev, kind, height, len(items), 0)
        offsets = []
        for item in items:
            offsets.append(len(body))
            body += item
        offsets.append(len(body))
        table = struct.pack(f">{len(offsets)}H", *reversed(offsets))
        return body + b"\0" * (BLOCK - len(body) - len(table)) + table

    nodes, height, root, leaves = [b""], 0, 0, 0    # node 0 (the header) is filled in last
    level = records
    while level:
        height += 1
        groups, used = [[]], 14 + 2
        for rec in level:
            size = len(rec[0]) + len(rec[1]) + 2
            if groups[-1] and used + size > BLOCK:
                groups.append([])
                used = 14 + 2
            groups[-1].append(rec)
            used += size
        first = len(nodes)
        for i, group in enumerate(groups):
            nodes.append(node(-1 if height == 1 else 0, height,
                              first + i - 1 if i else 0,
                              first + i + 1 if i + 1 < len(groups) else 0,
                              [k + v for k, v in group]))
        if height == 1:
            leaves = len(groups)
        if len(groups) == 1:
            root = first
            break
        # Parent level: each child's first key, pointing at the child.
        level = [(g[0][0], struct.pack(">I", first + i)) for i, g in enumerate(groups)]

    header = struct.pack(">HIIIIHHIIHIBBI64x", height, root, len(records),
                         1 if leaves else 0, leaves, BLOCK, max_key, len(nodes), 0, 0,
                         BLOCK, 0, compare, attributes)
    bitmap = bytearray(BLOCK - 14 - 106 - 128 - 8)
    if len(nodes) > len(bitmap) * 8:
        raise PublishError("too many files for the DMG builder")
    for i in range(len(nodes)):
        bitmap[i // 8] |= 0x80 >> i % 8
    nodes[0] = node(1, 0, 0, 0, [header, b"\0" * 128, bytes(bitmap)])
    return b"".join(nodes)


def write_hfs_dmg(volume: bytes, dest: Path) -> None:
    """Wrap an HFS+ volume in a GPT disk, then a zlib-compressed UDIF container."""
    guid = lambda tag: uuid.UUID(bytes=hashlib.sha256(tag + volume).digest()[:16], version=4)
    start, sectors = 40, len(volume) // SECTOR
    end = start + sectors - 1
    total = end + 1 + 6 + 32 + 1            # gap, backup table, backup header
    table = (uuid.UUID("48465300-0000-11AA-AA11-00306543ECAC").bytes_le + guid(b"part").bytes_le
             + struct.pack("<QQQ", start, end, 0) + "disk image".encode("utf-16-le")
             ).ljust(32 * SECTOR, b"\0")

    def gpt_header(here, other, table_lba):
        def pack(crc):
            return struct.pack("<8sIIIIQQQQ16sQIII", b"EFI PART", 0x10000, 92, crc, 0, here, other,
                               34, total - 34, guid(b"disk").bytes_le, table_lba, 128, 128,
                               zlib.crc32(table))
        return pack(zlib.crc32(pack(0))).ljust(SECTOR, b"\0")

    mbr = b"\0" * 446 + struct.pack("<B3sB3sII", 0, b"\0\2\0", 0xEE, b"\xff" * 3, 1, total - 1)
    mbr = mbr.ljust(510, b"\0") + b"\x55\xaa"
    parts = [
        ("Protective Master Boot Record (MBR : 0)", 0, mbr),
        ("GPT Header (Primary GPT Header : 1)", 1, gpt_header(1, total - 1, 2)),
        ("GPT Partition Data (Primary GPT Table : 2)", 2, table),
        (" (Apple_Free : 3)", 34, None),
        ("disk image (Apple_HFS : 4)", start, volume),
        (" (Apple_Free : 5)", end + 1, None),
        ("GPT Partition Data (Backup GPT Table : 6)", end + 7, table),
        ("GPT Header (Backup GPT Header : 7)", total - 1, gpt_header(total - 1, 1, end + 7)),
    ]
    write_udif(parts, dest, total, first_id=-1, variant=1, compress=True)


def write_udif(parts: list[tuple[str, int, bytes | None]], dest: Path, total: int,
               first_id: int, variant: int, compress: bool) -> None:
    """Write a UDIF (.dmg) file. parts: (name, first sector, data or None for a 6-sector gap)."""
    ZLIB, RAW, IGNORE, END = 0x80000005, 1, 2, 0xFFFFFFFF
    CHUNK = 2048  # sectors (1 MiB)
    checksum = lambda crc: struct.pack(">III124x", 2, 32, crc)
    fork, blkx, crcs = bytearray(), [], []
    for index, (name, lba, data) in enumerate(parts):
        count = len(data) // SECTOR if data is not None else 6
        runs = []
        if data is None:
            runs.append((IGNORE, 0, 0, count, len(fork), 0))
        elif not compress:
            runs.append((RAW, 0, 0, count, len(fork), len(data)))
            fork += data
        else:
            for s in range(0, count, CHUNK):
                n = min(CHUNK, count - s)
                packed = zlib.compress(data[s * SECTOR:(s + n) * SECTOR], 9)
                runs.append((ZLIB, 0, s, n, len(fork), len(packed)))
                fork += packed
        runs.append((END, 0, count, 0, len(fork), 0))
        crc = zlib.crc32(data) if data is not None else 0
        crcs.append(crc)
        mish = struct.pack(">4sIQQQII24x", b"mish", 1, lba, count, 0, CHUNK + 8 if data and compress else 0, index)
        mish += checksum(crc) + struct.pack(">I", len(runs))
        mish += b"".join(struct.pack(">IIQQQQ", *r) for r in runs)
        blkx.append({"Attributes": "0x0050", "CFName": name, "Data": mish,
                     "ID": str(first_id + index), "Name": name})

    # hdiutil writes these exact 1032 bytes into every image, and expects them.
    plst = bytearray(1032)
    plst[517] = plst[519] = 1
    plist = plistlib.dumps({"resource-fork": {"blkx": blkx, "plst": [
        {"Attributes": "0x0050", "Data": bytes(plst), "ID": "0", "Name": ""}]}})
    master = zlib.crc32(struct.pack(f">{len(crcs)}I", *crcs))
    koly = struct.pack(">4sIIIQQQQQII16s", b"koly", 4, 512, 1, 0, 0, len(fork), 0, 0, 1, 1,
                       hashlib.sha256(fork).digest()[:16])
    koly += checksum(zlib.crc32(fork)) + struct.pack(">QQ120x", len(fork), len(plist))
    koly += checksum(master) + struct.pack(">IQ12x", variant, total)
    assert len(koly) == 512
    dest.write_bytes(bytes(fork) + plist + koly)


def write_udf_dmg(volume: Volume, dest: Path) -> None:
    """The alternative to HFS+: a UDF (+ ISO 9660/Joliet) volume, uncompressed, no partitions."""
    import pycdlib
    from pycdlib.udf import _ostaunicode_zero_pad as ident

    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, vol_ident=re.sub(r"[^A-Z0-9_]", "_", volume.label.upper())[:32],
            joliet=3, rock_ridge="1.09", udf="2.60")
    # pycdlib always calls the UDF volume "CDROM"; this is the name Finder shows.
    for d in (iso.udf_main_descs, iso.udf_reserve_descs):
        d.pvds[0].vol_ident = ident(volume.label[:30], 32)
        d.impl_use[0].impl_use.log_vol_ident = ident(volume.label, 128)
        d.logical_volumes[0].logical_vol_ident = ident(volume.label, 128)
    iso.udf_file_set.file_set_ident = ident(volume.label[:30], 32)
    iso.udf_file_set.log_vol_ident = ident(volume.label, 128)

    paths = {ROOT: ("", "")}                # catalog ID -> (ISO path, real path)
    for n in volume.nodes.values():         # parents always come before their children
        if n.cnid == ROOT:
            continue
        iso_parent, real_parent = paths[n.parent]
        name = unicodedata.normalize("NFC", n.name).replace("/", ":")
        real = f"{real_parent}/{name}"
        if n.kind == DIR:
            iso_path = f"{iso_parent}/D{n.cnid}"
            paths[n.cnid] = iso_path, real
            iso.add_directory(iso_path=iso_path, rr_name=name, joliet_path=real, udf_path=real,
                              file_mode=n.mode)
        elif n.finder.startswith(b"slnk"):
            # In UDF "/" means the volume itself, so climb out of /Volumes/<name> instead.
            target = re.sub(r"^/", "../../", n.data.decode())
            iso.add_symlink(symlink_path=f"{iso_parent}/F{n.cnid}.;1", rr_symlink_name=name,
                            rr_path=target, joliet_path=real, udf_symlink_path=real, udf_target=target)
        else:
            iso.add_fp(io.BytesIO(n.data), len(n.data), iso_path=f"{iso_parent}/F{n.cnid}.;1",
                       rr_name=name, joliet_path=real, udf_path=real, file_mode=n.mode)
    image = io.BytesIO()
    iso.write_fp(image)
    iso.close()
    data = image.getvalue()
    data += b"\0" * (-len(data) % SECTOR)
    write_udif([("whole disk (UDF : 0)", 0, data)], dest, len(data) // SECTOR,
               first_id=0, variant=2, compress=False)


# -- Finder window -------------------------------------------------------------

@dataclass
class DmgLayout:
    window: tuple[int, int]
    icons: dict[str, tuple[int, int]]       # visible name -> centre
    files: list[Path]                       # Config.dmg_files, resolved
    background: tuple[str, bytes] | None    # file name, contents


def dmg_layout(cfg: Config, root: Path) -> DmgLayout:
    """Resolve and check everything about the DMG window."""
    from PIL import Image, ImageOps

    source, scale = None, 2 if cfg.dmg_background_hidpi else 1
    if cfg.dmg_background:
        path = root / Path(cfg.dmg_background).expanduser()
        try:
            source = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        except OSError as e:
            raise PublishError(f"cannot read dmg_background: {e}")
    window = tuple(cfg.dmg_window_size or
                   ([n // scale for n in source.size] if source else (640, 400)))

    background = None
    if source:
        if scale == 2 and (source.width < window[0] * 2 or source.height < window[1] * 2):
            log(f"warning: dmg_background is {source.width}x{source.height}; hidpi needs "
                f"{window[0] * 2}x{window[1] * 2} to look sharp")
        small, buf = ImageOps.fit(source, window), io.BytesIO()
        if scale == 1:
            background = "background.png", png(small)
        else:  # one TIFF holding both sizes, as `tiffutil -cathidpicheck` makes
            large = ImageOps.fit(source, (window[0] * 2, window[1] * 2))
            large.encoderinfo = {"dpi": (144, 144)}
            small.save(buf, "TIFF", save_all=True, append_images=[large], dpi=(72, 72),
                       compression="tiff_lzw")
            background = "background.tiff", buf.getvalue()

    files = []
    for value in cfg.dmg_files:
        path = root / Path(value).expanduser()
        if not path.exists():
            raise PublishError(f"dmg_files: no such file: {path}")
        files.append(path)
    app = f"{cfg.app_name}.app"
    shown = [app, "Applications", *(p.name for p in files)]
    if len(set(n.lower() for n in shown)) != len(shown):
        raise PublishError(f"two items in the DMG have the same name: {', '.join(shown)}")

    icons = {name.replace("{app}", app): tuple(pos) for name, pos in cfg.dmg_icons.items()}
    if unknown := set(icons) - set(shown):
        raise PublishError(f"dmg_icons: {', '.join(sorted(unknown))} not in the DMG, "
                           f"which has: {', '.join(shown)}")
    if any(len(pos) != 2 for pos in icons.values()):
        raise PublishError("dmg_icons: each position needs exactly two numbers")
    if missing := [n for n in shown if n not in icons]:
        step = window[0] / len(missing)
        row = max((y for _, y in icons.values()), default=0) + cfg.dmg_icon_size + 50
        icons |= {n: (round(step * (i + 0.5)), row) for i, n in enumerate(missing)}
    half = cfg.dmg_icon_size // 2
    for name, (x, y) in icons.items():
        if not (half <= x <= window[0] - half and half <= y <= window[1] - half):
            log(f"warning: '{name}' at {x},{y} is partly outside the {window[0]}x{window[1]} DMG window")
    return DmgLayout(window, icons, files, background)


def finder_metadata(cfg: Config, layout: DmgLayout, folder: int, cnid: int) -> bytes:
    """The .DS_Store that sets window size, icon positions and background."""
    from ds_store import DSStore
    from mac_alias import ALIAS_FIXED_DISK, ALIAS_KIND_FILE, Alias, TargetInfo, VolumeInfo

    (x, y), (w, h) = cfg.dmg_window_pos, layout.window
    window = {"WindowBounds": f"{{{{{x}, {y}}}, {{{w}, {h}}}}}", "ShowStatusBar": False,
              "ShowToolbar": False, "ShowTabView": False, "ShowPathbar": False,
              "ShowSidebar": False, "ContainerShowSidebar": False, "PreviewPaneVisibility": False,
              "SidebarWidth": 0}
    view = {"viewOptionsVersion": 1, "arrangeBy": "none", "labelOnBottom": True,
            "iconSize": float(cfg.dmg_icon_size), "textSize": float(cfg.dmg_text_size),
            "gridSpacing": 100.0, "gridOffsetX": 0.0, "gridOffsetY": 0.0,
            "scrollPositionX": 0.0, "scrollPositionY": 0.0,
            "showIconPreview": True, "showItemInfo": False, "backgroundType": 0,
            "backgroundColorRed": 1.0, "backgroundColorGreen": 1.0, "backgroundColorBlue": 1.0}
    if layout.background:
        name = layout.background[0]
        when = dt.datetime.fromtimestamp(NOW, dt.timezone.utc)
        view["backgroundType"] = 2
        # Only this alias, never a 'pBBk' bookmark as well: Finder prefers the bookmark,
        # cannot resolve one made offline, and then shows no background at all.
        view["backgroundImageAlias"] = Alias(
            volume=VolumeInfo(cfg.app_name, when, b"H+", ALIAS_FIXED_DISK, 0, b"\0\0",
                              posix_path=f"/Volumes/{cfg.app_name}"),
            target=TargetInfo(ALIAS_KIND_FILE, name, folder, cnid, when,
                              b"\0" * 4, b"\0" * 4, folder_name=".background", cnid_path=[folder],
                              carbon_path=f"{cfg.app_name}:.background:\0{name}",
                              posix_path=f"/.background/{name}"),
        ).to_bytes()

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "DS_Store"
        with DSStore.open(str(path), "w+") as d:
            d["."]["vSrn"] = ("long", 1)
            d["."]["bwsp"] = window
            d["."]["icvp"] = view
            d["."]["icvl"] = (b"type", b"icnv")
            for name, position in layout.icons.items():
                d[name]["Iloc"] = position
        return path.read_bytes()


def preview_dmg(cfg: Config, root: Path, dest: Path) -> None:
    """Draw an approximation of the DMG's Finder window."""
    from PIL import Image, ImageDraw, ImageFont

    layout, size, bar = dmg_layout(cfg, root), cfg.dmg_icon_size, 28
    w, h = layout.window
    canvas = Image.new("RGB", (w, h), "white")
    if layout.background:
        canvas.paste(Image.open(io.BytesIO(layout.background[1])))
    draw, font = ImageDraw.Draw(canvas), ImageFont.load_default(cfg.dmg_text_size)
    icon = cfg.icon_macos or cfg.icon
    for name, (x, y) in layout.icons.items():
        if name == f"{cfg.app_name}.app" and icon:
            image = load_icon(root / Path(icon).expanduser())(size)
            canvas.paste(image, (x - size // 2, y - size // 2), image)
        else:
            a, b = size * 0.42, size * 0.32
            is_folder = name == "Applications" or any(p.name == name and p.is_dir() for p in layout.files)
            if is_folder:
                draw.rounded_rectangle((x - a, y - b - size * .08, x, y), size * .05, "#4aa3df")
                draw.rounded_rectangle((x - a, y - b, x + a, y + b), size * .06, "#6fc0f0")
            else:
                draw.rounded_rectangle((x - b, y - a, x + b, y + a), size * .06, "#f4f4f4", "#999")
        label = name.removesuffix(".app")
        draw.text((x, y + size // 2 + 4), label, font=font, fill="black", anchor="ma")
    frame = Image.new("RGB", (w, h + bar), "#e8e8e8")
    frame.paste(canvas, (0, bar))
    draw = ImageDraw.Draw(frame)
    for i, colour in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        draw.ellipse((10 + 20 * i, 8, 22 + 20 * i, 20), colour)
    draw.text((w // 2, bar // 2), cfg.app_name, font=ImageFont.load_default(13), fill="#333", anchor="mm")
    frame.save(dest, "PNG")


def package_macos(app: App, stem: str, triples: tuple[str, ...], out: Path) -> Path:
    cfg = app.cfg
    layout = dmg_layout(cfg, app.root)      # before compiling, so mistakes show up at once
    exe = make_universal([cargo_build(app, t).read_bytes() for t in triples])
    icon = icon_for(app, "macos")
    icns = make_icns(icon) if icon else None
    dest = out / f"{stem}.dmg"

    with tempfile.TemporaryDirectory() as tmp:
        bundle = build_app_bundle(app, exe, icns, Path(tmp))
        log("signing " + ("with " + cfg.macos_sign_p12 if cfg.macos_sign_p12 else "ad hoc"))
        codesign(app, bundle)

        volume, hfs = Volume(cfg.app_name), cfg.dmg_filesystem == "hfs+"
        volume.add_tree(ROOT, bundle)
        volume.add_symlink(ROOT, "Applications", "/Applications")
        for path in layout.files:
            volume.add_tree(ROOT, path)
        folder = image = 0
        if layout.background:
            folder = volume.add_dir(ROOT, ".background")
            image = volume.add_file(folder, *layout.background)
            if not hfs:
                # Catalog IDs mean nothing in UDF: use unlikely ones, so Finder goes by path.
                folder, image = 1000, 1001
        if icns and hfs:                    # UDF cannot store the "has custom icon" flag
            volume.add_file(ROOT, ".VolumeIcon.icns", icns, kind=b"icnC")
            volume.use_custom_icon()
        volume.add_file(ROOT, ".DS_Store", finder_metadata(cfg, layout, folder, image))
        if hfs:
            write_hfs_dmg(volume.build_hfs(), dest)
        else:
            write_udf_dmg(volume, dest)

    if cfg.macos_sign_p12:
        codesign(app, dest)
        if cfg.macos_notary_key:
            log("notarizing (this can take a few minutes)")
            run([rcodesign(), "notary-submit", "--api-key-file", app.path(cfg.macos_notary_key),
                 "--staple", dest], capture_output=True, text=True)
    return dest


# ==============================================================================
# Command line
# ==============================================================================

PACKAGERS = {"linux": package_linux, "windows": package_windows, "macos": package_macos}


def icon_position(value: str) -> tuple[str, tuple[int, int]]:
    name, x, y = value.rsplit(":", 2)
    return name, (int(x), int(y))


def parse_args() -> tuple[Config, list[str], str | None]:
    ap = argparse.ArgumentParser(
        description="Build and package ferry for Linux, macOS and Windows.",
        epilog="targets: linux, windows, macos, all, or one of " + ", ".join(TARGETS))
    ap.add_argument("targets", nargs="*", metavar="TARGET", help="default: Config.targets")
    ap.add_argument("--dmg-preview", metavar="FILE.png", help="draw the DMG window and exit")
    ap.add_argument("--dmg-icon", metavar="NAME:X:Y", type=icon_position, action="append", default=[],
                    help="icon centre in the DMG window, repeatable; NAME may be {app}")
    cfg = Config()
    for f in dataclasses.fields(Config):
        default = getattr(cfg, f.name)
        if f.name == "targets" or isinstance(default, dict):
            continue
        flag, opts = "--" + f.name.replace("_", "-"), {"default": None, "help": f"default: {default}"}
        if isinstance(default, bool):
            ap.add_argument(flag, action=argparse.BooleanOptionalAction, **opts)
        elif isinstance(default, tuple) or f.name == "dmg_window_size":
            kind = str if default == () or default and isinstance(default[0], str) else int
            ap.add_argument(flag, metavar="A,B", type=lambda s, k=kind: tuple(k(v) for v in s.split(",") if v), **opts)
        else:
            ap.add_argument(flag, metavar="VALUE", type=int if isinstance(default, int) else str, **opts)
    args = vars(ap.parse_args())
    preview, positions = args.pop("dmg_preview"), dict(args.pop("dmg_icon"))
    if f"{args['app_name'] or cfg.app_name}.app" in positions:
        positions["{app}"] = positions.pop(f"{args['app_name'] or cfg.app_name}.app")
    cfg.dmg_icons = cfg.dmg_icons | positions

    names: list[str] = []
    for want in args.pop("targets") or cfg.targets:
        if want in TARGETS:
            match = [want]
        else:
            match = [t for t in cfg.targets if want in ("all", t.split("-")[0])]
        if not match:
            ap.error(f"unknown target '{want}'; choose linux, windows, macos, all or " + ", ".join(TARGETS))
        names += [m for m in match if m not in names]
    return dataclasses.replace(cfg, **{k: v for k, v in args.items() if v is not None}), names, preview


def validate(cfg: Config) -> None:
    if not re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", cfg.bundle_id):
        raise PublishError(f"bundle_id must look like com.example.ferry, not {cfg.bundle_id!r}")
    if cfg.bundle_id.startswith("com.example."):
        log("warning: bundle_id is still the com.example placeholder; set your own before releasing")
    for value in (cfg.app_name, cfg.exe_name):
        if not value or re.search(r'[/\\:*?"<>|\x00-\x1f]', value):
            raise PublishError(f"not usable as a file name: {value!r}")
    if len(cfg.dmg_window_pos) != 2 or len(cfg.dmg_window_size or (0, 0)) != 2:
        raise PublishError("dmg_window_pos and dmg_window_size need exactly two numbers")
    if not 16 <= cfg.dmg_icon_size <= 512 or not 10 <= cfg.dmg_text_size <= 16:
        raise PublishError("Finder allows dmg_icon_size 16-512 and dmg_text_size 10-16")
    if cfg.dmg_filesystem not in ("hfs+", "udf"):
        raise PublishError(f"dmg_filesystem must be hfs+ or udf, not {cfg.dmg_filesystem!r}")


def main() -> int:
    cfg, names, preview = parse_args()
    try:
        validate(cfg)
        root = find_workspace(cfg)
        if preview:
            preview_dmg(cfg, root, Path(preview))
            log(f"-> {preview}")
            return 0
        metadata = json.loads(run(["cargo", "metadata", "--no-deps", "--format-version=1"],
                                  cwd=root, stdout=subprocess.PIPE, text=True).stdout)
        install_rust_targets(sorted({t for n in names for t in TARGETS[n]}), root)
        report_ignored_flags(root)
        out = root / cfg.out_dir
        out.mkdir(parents=True, exist_ok=True)
    except PublishError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    built, failed, versions = [], [], set()
    for name in names:
        print(f"\n[{name}]", flush=True)
        os_name = name.split("-")[0]
        try:
            app = resolve_app(cfg, root, metadata, os_name)
            stem = f"{cfg.exe_name}-{app.version}-{name}"
            built.append(PACKAGERS[os_name](app, stem, TARGETS[name], out))
            versions.add(app.version)
            log(f"-> {built[-1]}")
        except PublishError as e:
            print(f"error: {name}: {e}", file=sys.stderr)
            failed.append(name)

    print()
    if built:
        # Includes this version's packages from earlier, partial runs.
        packages = sorted({p for v in versions for p in out.glob(f"{cfg.exe_name}-{v}-*")})
        sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in packages)
        (out / "SHA256SUMS").write_text(sums)
        for p in built:
            print(f"{p.stat().st_size / 1e6:8.1f} MB  {p}")
    if failed:
        print(f"FAILED: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
