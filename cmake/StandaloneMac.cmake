# Tools for the full Apple Silicon build. All downloads use the same verified
# cache as OpenSplat and are only needed on the build machine.
find_program(viewer_pkg_config pkg-config REQUIRED)
set(mac_scripts "${CMAKE_CURRENT_LIST_DIR}/../packaging/macos")
set(downloads "${VIEWER_OPENSPLAT_DOWNLOAD_DIR}")
set(x264_rev b35605ace3ddf7c1a5d67a2eb553f034aef41d55)
trainer_download(x264-b35605a.tar.gz
    "https://code.videolan.org/videolan/x264/-/archive/${x264_rev}/x264-${x264_rev}.tar.gz"
    cd71a7515b0e9a012e1ac9b1f8415bebcaf6fc97d4db32286642ac4c0fbe24f9)
trainer_download(ffmpeg-7.1.6.tar.xz "https://ffmpeg.org/releases/ffmpeg-7.1.6.tar.xz"
    d1406dea139dba8b99409d78222272fe25fe30cc5dad7e11c70874f45e4ed17f)
set(encoder "${reducer_dir}/ffmpeg")
add_custom_command(OUTPUT "${encoder}"
    COMMAND /bin/bash "${mac_scripts}/build-ffmpeg.sh" "${downloads}" "${deps}/encoder" "${VIEWER_OPENSPLAT_JOBS}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${reducer_dir}" "${notice_dir}"
    COMMAND "${CMAKE_COMMAND}" -E copy "${deps}/encoder/FFmpeg-LICENSE.txt" "${deps}/encoder/x264-LICENSE.txt" "${notice_dir}"
    COMMAND "${CMAKE_COMMAND}" -E copy "${deps}/encoder/ffmpeg" "${encoder}"
    COMMAND "${trainer_codesign}" --force --sign - --timestamp=none "${encoder}"
    DEPENDS "${mac_scripts}/build-ffmpeg.sh" "${downloads}/x264-b35605a.tar.gz" "${downloads}/ffmpeg-7.1.6.tar.xz"
    COMMENT "Building standalone FFmpeg with static x264" VERBATIM)

add_custom_target(viewer_macos_helpers DEPENDS "${encoder}")
