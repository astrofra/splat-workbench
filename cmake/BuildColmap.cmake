cmake_minimum_required(VERSION 3.26)
file(MAKE_DIRECTORY "${cache}")
file(LOCK "${cache}/build.lock" GUARD PROCESS TIMEOUT 1800)
set(source "${cache}/colmap-${version}")
set(ports "${cache}/vcpkg")
set(build "${cache}/native")
if(NOT EXISTS "${source}/CMakeLists.txt")
    file(ARCHIVE_EXTRACT INPUT "${downloads}/colmap-${version}.tar.gz" DESTINATION "${cache}")
endif()
if(NOT EXISTS "${ports}/.vcpkg-root")
    file(ARCHIVE_EXTRACT INPUT "${downloads}/vcpkg-127402f.tar.gz" DESTINATION "${cache}")
    file(RENAME "${cache}/vcpkg-${vcpkg_ref}" "${ports}")
endif()
set(ENV{VCPKG_DISABLE_METRICS} 1)
set(ENV{VCPKG_MAX_CONCURRENCY} "${jobs}")
if(APPLE)
    set(triplet arm64-workbench)
    set(bootstrap /bin/bash bootstrap-vcpkg.sh)
    set(vcpkg "${ports}/vcpkg")
    set(ENV{VCPKG_FORCE_SYSTEM_BINARIES} 1)
    find_path(omp_root include/omp.h HINTS ENV OpenMP_ROOT /opt/homebrew/opt/libomp REQUIRED)
    set(platform -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=14.0 "-DOpenMP_ROOT=${omp_root}")
else()
    set(triplet x64-windows-static-md-release)
    set(bootstrap cmd /c bootstrap-vcpkg.bat)
    set(vcpkg "${ports}/vcpkg.exe")
endif()
if(NOT EXISTS "${vcpkg}")
    execute_process(COMMAND ${bootstrap} -disableMetrics WORKING_DIRECTORY "${ports}" COMMAND_ERROR_IS_FATAL ANY)
endif()

# Use the extracted, pinned registry directly. Keep COLMAP's overlay ports for
# METIS/GKlib, and leave the GUI, downloads, Python and dense stereo disabled.
configure_file("${source}/vcpkg.json" "${cache}/manifest/vcpkg.json" COPYONLY)
execute_process(COMMAND "${vcpkg}" install "--triplet=${triplet}" "--overlay-triplets=${driver}"
    "--overlay-ports=${source}/cmake/vcpkg/ports" "--x-manifest-root=${cache}/manifest"
    "--x-install-root=${cache}/installed" "--x-buildtrees-root=${cache}/buildtrees"
    "--x-packages-root=${cache}/packages" --no-print-usage --x-no-default-features
    WORKING_DIRECTORY "${cache}" COMMAND_ERROR_IS_FATAL ANY)
execute_process(COMMAND "${CMAKE_COMMAND}" -S "${driver}" -B "${build}" -G Ninja
    "-DCMAKE_MAKE_PROGRAM=${ninja}" -DCMAKE_BUILD_TYPE=Release -DCMAKE_POLICY_VERSION_MINIMUM=3.5
    "-DCMAKE_TOOLCHAIN_FILE=${ports}/scripts/buildsystems/vcpkg.cmake" -DVCPKG_MANIFEST_MODE=OFF
    "-DVCPKG_INSTALLED_DIR=${cache}/installed" "-DVCPKG_TARGET_TRIPLET=${triplet}"
    "-DCOLMAP_ROOT=${source}" "-DJSON_INCLUDE=${json_include}" ${platform}
    COMMAND_ERROR_IS_FATAL ANY)
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${build}" --target splat-sfm --parallel "${jobs}"
    COMMAND_ERROR_IS_FATAL ANY)

get_filename_component(folder "${worker}" DIRECTORY)
get_filename_component(name "${worker}" NAME)
file(MAKE_DIRECTORY "${folder}" "${notices}")
file(COPY_FILE "${build}/${name}" "${worker}")
if(APPLE)
    execute_process(COMMAND /usr/bin/strip -x "${worker}" COMMAND_ERROR_IS_FATAL ANY)
    execute_process(COMMAND /usr/bin/codesign --force --sign - --timestamp=none "${worker}" COMMAND_ERROR_IS_FATAL ANY)
endif()
execute_process(COMMAND "${worker}" --version OUTPUT_VARIABLE actual
    OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
if(NOT actual STREQUAL "COLMAP ${version}")
    message(FATAL_ERROR "Unexpected reconstruction worker: ${actual}")
endif()
file(COPY "${source}/COPYING.txt" DESTINATION "${notices}")
file(COPY_FILE "${source}/src/thirdparty/VLFeat/LICENSE" "${notices}/VLFeat.txt")
file(COPY_FILE "${build}/_deps/faiss-src/LICENSE" "${notices}/Faiss.txt")
file(COPY_FILE "${build}/_deps/poselib-src/LICENSE" "${notices}/PoseLib.txt")
file(GLOB copyrights "${cache}/installed/${triplet}/share/*/copyright")
foreach(notice IN LISTS copyrights)
    get_filename_component(dir "${notice}" DIRECTORY)
    get_filename_component(package "${dir}" NAME)
    file(COPY_FILE "${notice}" "${notices}/${package}.txt")
endforeach()
