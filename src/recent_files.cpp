#include "recent_files.h"
#include "training_files.h"
#include "work_directory.h"

#ifdef _WIN32
#include <windows.h>
#endif
#include <foundation/dir.h>
#include <foundation/path_tools.h>
#include <foundation/string.h>
#include <json.hpp>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>

namespace viewer {
namespace {

constexpr size_t limit = 10;

bool same_path(const std::string &a, const std::string &b) {
#ifdef _WIN32
    return CompareStringOrdinal(native_name(a).c_str(), -1, native_name(b).c_str(), -1, TRUE) == CSTR_EQUAL;
#else
    return a == b;
#endif
}

} // namespace

std::string recent_files_path() {
#ifdef _WIN32
    const auto home = _wgetenv(L"LOCALAPPDATA");
    if (!home || !*home) return {};
    const auto base = hg::wchar_to_utf8(home);
#else
    const auto home = std::getenv("HOME");
    if (!home || !*home) return {};
    const auto base = hg::PathJoin(home, "Library/Application Support");
#endif
    return hg::PathJoin(base, "Splat Workbench", "recent-files.json");
}

void RecentFiles::load(const std::string &filename) {
    storage = filename;
    entries.clear();
    if (storage.empty()) return;
    std::ifstream input(native_name(storage).c_str(), std::ios::binary | std::ios::ate);
    if (!input || input.tellg() > 1024 * 1024) return;
    input.seekg(0);
    const auto data = nlohmann::json::parse(input, nullptr, false);
    if (!data.is_array()) return;
    // Avoid probing removable or network volumes just to show a menu.
    for (const auto &item : data) {
        if (!item.is_string()) continue;
        const auto path = item.get<std::string>();
        if (path.find('\0') != std::string::npos || (!hg::IsPathAbsolute(path) && path.compare(0, 2, "//") != 0)) continue;
        if (std::none_of(entries.begin(), entries.end(), [&](const std::string &other) { return same_path(other, path); }))
            entries.push_back(path);
        if (entries.size() == limit) break;
    }
}

void RecentFiles::remember(const std::string &path) {
    const auto file = resolved_path(path);
    if (file.empty() || (!entries.empty() && entries.front() == file)) return;
    entries.erase(std::remove_if(entries.begin(), entries.end(),
        [&](const std::string &other) { return same_path(other, file); }), entries.end());
    entries.insert(entries.begin(), file);
    if (entries.size() > limit) entries.resize(limit);
    save();
}

void RecentFiles::clear() {
    entries.clear();
    save();
}

void RecentFiles::save() const {
    if (storage.empty()) return;
    try {
        const auto parent = hg::GetFilePath(storage);
        if (!hg::IsDir(parent.c_str()) && !hg::MkTree(parent.c_str(), 0700)) return;
        WorkDirectory staging(parent);
        const auto temp = staging.file("recent.json");
        std::ofstream out(native_name(temp).c_str(), std::ios::binary);
        out << nlohmann::json(entries).dump(2) << '\n';
        out.close();
        if (!out) return;
#ifdef _WIN32
        MoveFileExW(native_name(temp).c_str(), native_name(storage).c_str(), MOVEFILE_REPLACE_EXISTING);
#else
        std::rename(temp.c_str(), storage.c_str());
#endif
    } catch (const std::exception &) {
        // A read-only profile must not prevent the viewer from opening files.
    }
}

} // namespace viewer
