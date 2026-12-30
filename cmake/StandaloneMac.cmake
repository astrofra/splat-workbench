# Tools for the full Apple Silicon build. All downloads use the same verified
# cache as OpenSplat and are only needed on the build machine.
find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)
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

set(python_tar python-3.13.18-macos-arm64.tar.gz)
set(numpy_whl numpy-2.3.5-cp313-cp313-macosx_14_0_arm64.whl)
set(colmap_whl pycolmap-4.2.1-cp313-cp313-macosx_14_0_arm64.whl)
trainer_download("${python_tar}"
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz"
    d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8)
trainer_download("${numpy_whl}"
    "https://files.pythonhosted.org/packages/78/da/8c7738060ca9c31b30e9301ee0cf6c5ffdbf889d9593285a1cead337f9a5/${numpy_whl}"
    ccc933afd4d20aad3c00bcef049cb40049f7f196e0397f1109dba6fed63267b0)
trainer_download("${colmap_whl}"
    "https://files.pythonhosted.org/packages/1e/33/37c56b31f8678e12453f82f661f587d62c7d1dd14884a75afc2026194ac4/${colmap_whl}"
    a9bcc24a5980f34293f899d5bff2c0abfe4e33d9a73c54b7d2c748c224d20659)
set(sfm "${reducer_dir}/PyCOLMAP.app")
set(sfm_inputs "${downloads}/${python_tar}" "${downloads}/${numpy_whl}" "${downloads}/${colmap_whl}")
add_custom_command(OUTPUT "${sfm}/Contents/_CodeSignature/CodeResources"
    COMMAND "${Python3_EXECUTABLE}" -B "${mac_scripts}/stage_sfm.py" "${sfm}" "${notice_dir}" ${sfm_inputs}
    DEPENDS "${mac_scripts}/stage_sfm.py" ${sfm_inputs}
    COMMENT "Packaging the isolated PyCOLMAP reconstruction helper" VERBATIM)
add_custom_target(viewer_macos_helpers DEPENDS "${encoder}" "${sfm}/Contents/_CodeSignature/CodeResources")
