#!/usr/bin/env bash
set -euo pipefail

# Encode once and move the movie box by remuxing without transcoding.
cd fixtures/generated
ffmpeg -nostdin -y -v error -f lavfi -i testsrc2=s=640x360:r=25 \
    -f lavfi -i anullsrc=r=48000:cl=stereo -t 32 -map 0:v -map 1:a \
    -c:v libx264 -threads:v 1 -preset veryfast -profile:v high -bf 0 \
    -b:v 32M -maxrate 32M -bufsize 32M -x264-params nal-hrd=cbr \
    -video_track_timescale 90000 -c:a aac -profile:a aac_low large-end.mp4
ffmpeg -nostdin -y -v error -i large-end.mp4 -map 0 -c copy \
    -movflags +faststart large-front.mp4
