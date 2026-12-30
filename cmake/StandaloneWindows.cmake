# Ship the static encoder and its notices. ffprobe and ffplay are not runtime tools.
set(ffmpeg_version 9.1)
set(ffmpeg_package "ffmpeg-${ffmpeg_version}-essentials_build")
set(ffmpeg_dir "${deps}/${ffmpeg_package}")
trainer_download("${ffmpeg_package}.zip"
    "https://github.com/GyanD/codexffmpeg/releases/download/${ffmpeg_version}/${ffmpeg_package}.zip"
    b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd)
if(NOT EXISTS "${ffmpeg_dir}/bin/ffmpeg.exe" OR NOT EXISTS "${ffmpeg_dir}/LICENSE"
        OR NOT EXISTS "${ffmpeg_dir}/README.txt")
    file(ARCHIVE_EXTRACT INPUT "${VIEWER_OPENSPLAT_DOWNLOAD_DIR}/${ffmpeg_package}.zip"
        DESTINATION "${deps}" PATTERNS "${ffmpeg_package}/bin/ffmpeg.exe"
        "${ffmpeg_package}/LICENSE" "${ffmpeg_package}/README.txt")
endif()

add_custom_target(viewer_ffmpeg
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${reducer_dir}" "${notice_dir}/FFmpeg"
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${ffmpeg_dir}/bin/ffmpeg.exe" "${reducer_dir}"
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${ffmpeg_dir}/LICENSE" "${ffmpeg_dir}/README.txt" "${notice_dir}/FFmpeg"
    COMMENT "Staging FFmpeg with libx264" VERBATIM)
install(PROGRAMS "${reducer_dir}/ffmpeg.exe" DESTINATION tools COMPONENT viewer)
install(DIRECTORY "${notice_dir}/FFmpeg" DESTINATION licenses COMPONENT viewer)
