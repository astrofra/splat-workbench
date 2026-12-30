#pragma once

#include <string>
#include <vector>

namespace viewer {

std::string recent_files_path();

class RecentFiles {
public:
    void load(const std::string &filename);
    void remember(const std::string &path);
    void clear();
    const std::vector<std::string> &files() const { return entries; }

private:
    void save() const;
    std::string storage;
    std::vector<std::string> entries;
};

} // namespace viewer
