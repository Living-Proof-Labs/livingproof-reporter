#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Regenerates media/unitree-g1-stock-mujoco-out-and-back-20.webm, the sample
# trial screencast of one run. Example data: a plain animated scene, a dot
# walking out and back along a lane, with "EXAMPLE DATA" written on it. Nothing
# here was simulated or recorded. The file has the shape livingproof-sim-mujoco
# writes: VP9 in WebM at 640x480. Needs ffmpeg with libvpx-vp9 and drawtext.
# The output is committed, so generate.py does not need ffmpeg.
set -eu
cd "$(dirname "$0")/media"
text() { printf "drawtext=text='%s':fontcolor=%s:fontsize=%s:x=%s:y=%s" "$1" "$2" "$3" "$4" "$5"; }
# Out for 3 s and back for 3 s along a 480 px lane: x = 80 + 480 * triangle(t / 3).
lane="drawbox=x=40:y=270:w=560:h=4:color=0x4a6a7a:t=fill,drawbox=x=40:y=230:w=4:h=80:color=0x4a6a7a:t=fill,drawbox=x=596:y=230:w=4:h=80:color=0x4a6a7a:t=fill"
walker=$(text 'O' 0x64dfc7 56 "80+480*(1-abs(1-mod(t\\,6)/3))" 215)
ffmpeg -hide_banner -loglevel error -f lavfi -i "color=c=0x16222a:s=640x480:r=25:d=6" \
  -vf "$lane,$walker,$(text 'EXAMPLE DATA' white 40 '(w-tw)/2' 70),$(text 'a made-up walk, not a recording' 0xb8c4cc 20 '(w-tw)/2' 130)" \
  -c:v libvpx-vp9 -b:v 40k -crf 45 -g 50 -pix_fmt yuv420p -an -y unitree-g1-stock-mujoco-out-and-back-20.webm
