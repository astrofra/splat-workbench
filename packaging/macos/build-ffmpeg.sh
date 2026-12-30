#!/bin/bash
# Build the exact raw RGBA -> H.264/MP4 pipeline used by src/video.cpp.
set -euo pipefail
export LC_ALL=C MACOSX_DEPLOYMENT_TARGET=14.0
downloads="$1"
output="$2"
jobs="$3"
work="$(mktemp -d /tmp/splat-ffmpeg.XXXXXX)"
trap 'rm -r "$work"' EXIT

mkdir "$work/x264" "$work/ffmpeg"
tar -xzf "$downloads/x264-b35605a.tar.gz" --strip-components=1 -C "$work/x264"
tar -xJf "$downloads/ffmpeg-7.1.6.tar.xz" --strip-components=1 -C "$work/ffmpeg"
cd "$work/x264"
./configure --prefix="$work/local" --enable-static --disable-cli --disable-opencl --bit-depth=8
make -j"$jobs" install

cd "$work/ffmpeg"
export PKG_CONFIG_LIBDIR="$work/local/lib/pkgconfig"
unset PKG_CONFIG_PATH
./configure --disable-autodetect --disable-network --disable-debug --disable-doc \
    --disable-programs --enable-ffmpeg --disable-everything --disable-avdevice --disable-postproc \
    --enable-static --disable-shared --enable-gpl --enable-libx264 \
    --enable-protocol=file,pipe --enable-demuxer=rawvideo --enable-decoder=rawvideo \
    --enable-filter=scale,format,setparams --enable-encoder=libx264 --enable-muxer=mp4
make -j"$jobs" ffmpeg
mkdir -p "$output"
cp COPYING.GPLv2 "$output/FFmpeg-LICENSE.txt"
cp "$work/x264/COPYING" "$output/x264-LICENSE.txt"
cp ffmpeg "$output/ffmpeg"
