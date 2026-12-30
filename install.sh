#!/bin/sh
# Installs or updates later for this user:
#   curl -fsSL https://raw.githubusercontent.com/Rohithgilla12/later/main/install.sh | sh
# LATER_BIN chooses the folder (default ~/.local/bin). It changes no MCP configuration.
# To remove it: take `later --as NAME` out of your MCP configuration, then
#   rm ~/.local/bin/later; rm -r ~/Library/Application\ Support/Later
set -eu
bin=${LATER_BIN:-$HOME/.local/bin}
from=${LATER_FROM:-https://github.com/Rohithgilla12/later/releases/latest/download}
say() { printf 'later: %s\n' "$*" >&2; }
stop() { say "$*"; exit 1; }

[ "$(uname -s)-$(uname -m)" = Darwin-arm64 ] || stop "this needs a Mac with Apple silicon"
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 15 ] || stop "this needs macOS 15 or later"

mkdir -p "$bin"
tmp=$(mktemp -d "$bin/.later-XXXXXX"); trap 'rm -rf "$tmp"' EXIT
name=later-macos-arm64.tar.gz
curl -fsSL -o "$tmp/$name" "$from/$name"
curl -fsSL -o "$tmp/$name.sha256" "$from/$name.sha256"
(cd "$tmp" && shasum -a 256 -c "$name.sha256" >/dev/null) || stop "the download is damaged"
tar -xzf "$tmp/$name" -C "$tmp"
# Sessions that are open keep the old program, because the file is replaced and not written over.
mv -f "$tmp/later/later" "$bin/later"
say "installed $bin/later"
say "next: put $bin/later --as NAME in front of a server's command. See https://github.com/Rohithgilla12/later"
