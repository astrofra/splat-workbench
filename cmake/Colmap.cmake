# Build the native headless worker independently of the HARFANG and Torch ABIs.
# Keep its static dependencies in a persistent directory across clean rebuilds.
set(colmap_version 4.2.1)
set(vcpkg_ref 127402f1c75bb3d5ff6bce04b285faa4930a5aca)
set(VIEWER_COLMAP_BUILD_DIR "${VIEWER_OPENSPLAT_DOWNLOAD_DIR}/colmap-${colmap_version}"
    CACHE PATH "Persistent native COLMAP build directory")
trainer_download(colmap-${colmap_version}.tar.gz
    "https://codeload.github.com/colmap/colmap/tar.gz/refs/tags/${colmap_version}"
    15fb9e333541676e4ee9bc5d8ab95a3ed6e549a20eb13fc5aafd04ca06c76c88)
# The port registry is pinned to COLMAP's own vcpkg-configuration.json baseline.
trainer_download(vcpkg-127402f.tar.gz
    "https://codeload.github.com/microsoft/vcpkg/tar.gz/${vcpkg_ref}"
    b3c20ce321065f5e166926df81cf73c3441b8d4aa7ed70b895d87f50f49af329)

set(sfm_name "splat-sfm${CMAKE_EXECUTABLE_SUFFIX}")
set(sfm_worker "${reducer_dir}/${sfm_name}")
set(sfm_source "${CMAKE_CURRENT_SOURCE_DIR}/tools/colmap")
set(sfm_builder "${CMAKE_CURRENT_LIST_DIR}/BuildColmap.cmake")
add_custom_command(OUTPUT "${sfm_worker}" "${notice_dir}/COLMAP/COPYING.txt"
    COMMAND "${CMAKE_COMMAND}" "-Dcache=${VIEWER_COLMAP_BUILD_DIR}" "-Dversion=${colmap_version}"
        "-Dvcpkg_ref=${vcpkg_ref}" "-Ddownloads=${VIEWER_OPENSPLAT_DOWNLOAD_DIR}"
        "-Ddriver=${sfm_source}" "-Djson_include=${HG_CPPSDK_PATH}/include/extern/json"
        "-Dninja=${opensplat_ninja}" "-Djobs=${VIEWER_OPENSPLAT_JOBS}"
        "-Dworker=${sfm_worker}" "-Dnotices=${notice_dir}/COLMAP" -P "${sfm_builder}"
    DEPENDS "${sfm_source}/main.cpp" "${sfm_source}/CMakeLists.txt" "${sfm_source}/arm64-workbench.cmake"
        "${sfm_builder}" "${CMAKE_CURRENT_LIST_FILE}" "${HG_CPPSDK_PATH}/include/extern/json/json.hpp"
    COMMENT "Building the native COLMAP reconstruction worker" VERBATIM USES_TERMINAL)
add_custom_target(viewer_colmap DEPENDS "${sfm_worker}" "${notice_dir}/COLMAP/COPYING.txt")
if(WIN32)
    # The installed MSVC OpenMP runtime must be available for the version probe.
    add_dependencies(viewer_colmap viewer_reducer)
    install(PROGRAMS "${sfm_worker}" DESTINATION tools COMPONENT viewer)
    install(DIRECTORY "${notice_dir}/COLMAP" DESTINATION licenses COMPONENT viewer)
endif()
