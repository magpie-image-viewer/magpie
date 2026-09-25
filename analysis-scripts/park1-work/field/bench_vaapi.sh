#!/bin/bash
cd /dev/shm
HW="-init_hw_device vaapi=va:/dev/dri/renderD128 -hwaccel vaapi -hwaccel_output_format vaapi -hwaccel_device va"
IN="-stream_loop 4 -framerate 30 -i /dev/shm/fb_%02d.jpg"
run() { local name=$1; shift; local t0=$(date +%s.%N); ffmpeg -hide_banner -loglevel error "$@"; local rc=$?; local t1=$(date +%s.%N); echo "$name rc=$rc $(echo "($t1-$t0)*1000/100" | bc -l | cut -c1-6) ms/frame (100 frames)"; }
for rep in 1 2; do
run hw_keep_on_gpu $HW $IN -f null -
run hw_download_y $HW $IN -vf "hwdownload,format=yuyv422" -f rawvideo -y /dev/null
run hw_download_nv12 $HW $IN -vf "scale_vaapi=format=nv12,hwdownload,format=nv12" -f rawvideo -y /dev/null
run cpu_mjpeg_1thr -threads 1 $IN -f null -
run cpu_mjpeg_16thr -threads 16 $IN -f null -
done
