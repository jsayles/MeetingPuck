#!/bin/sh
# Clone (or update) Seeed's XVF3800 repo into vendor/.
# It holds the USB firmware images and Seeed's reference host-control tools.
# The repo has no license file, so it stays out of git (see .gitignore).
set -eu

cd "$(dirname "$0")/.."
dest="vendor/reSpeaker_XVF3800_USB_4MIC_ARRAY"

if [ -d "$dest/.git" ]; then
    git -C "$dest" pull --ff-only
else
    mkdir -p vendor
    git clone --depth 1 https://github.com/respeaker/reSpeaker_XVF3800_USB_4MIC_ARRAY.git "$dest"
fi

echo "Firmware: $dest/xmos_firmwares/usb/"
