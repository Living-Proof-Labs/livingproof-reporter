#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Regenerates the placeholder media in media/. Example data: plain coloured
# frames with "EXAMPLE DATA" written on them. Nothing here was recorded.
# Needs ffmpeg with drawtext. The outputs are committed, so generate.py does
# not need ffmpeg.
set -eu
cd "$(dirname "$0")/media"
text() { printf "drawtext=text='%s':fontcolor=white:fontsize=%s:x=(w-tw)/2:y=%s" "$1" "$2" "$3"; }
i=1
for colour in 0x1b2a3a 0x2a3a1b 0x3a1b2a; do
  ffmpeg -hide_banner -loglevel error -f lavfi -i "color=c=$colour:s=320x180:d=1" \
    -vf "$(text 'EXAMPLE DATA' 26 60),$(text "made-up frame $i of 3" 16 110)" \
    -frames:v 1 -y "frame-$i.png"
  i=$((i + 1))
done
ffmpeg -hide_banner -loglevel error -f lavfi -i "color=c=0x1b2a3a:s=320x180:d=3:r=10" \
  -vf "$(text 'EXAMPLE DATA' 26 50),drawtext=text='>>':fontcolor=0x64dfc7:fontsize=28:x='20+t*80':y=100,$(text 'made-up clip' 16 150)" \
  -c:v libvpx-vp9 -b:v 60k -pix_fmt yuv420p -an -y clip.webm
