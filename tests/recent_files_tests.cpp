#include "recent_files.h"
#include "training_files.h"
#include "work_directory.h"

#include <fstream>
#include <iostream>

#define CHECK(condition) do { if (!(condition)) { \
    std::cerr << "Failed at line " << __LINE__ << ": " #condition "\n"; return 1; \
} } while (false)

int main() {
    using namespace viewer;
    WorkDirectory temp;
    const auto storage = temp.file("User Settings/Workbench/recent-files.json");
    RecentFiles history;
    history.load(storage);
    CHECK(history.files().empty());
    std::vector<std::string> paths;
    for (int i = 0; i < 12; ++i) {
        const auto file = temp.file(u8"\u00c9t\u00e9 ## " + std::to_string(i) + ".hgs");
        CHECK(std::ofstream(native_name(file).c_str()).good());
        paths.push_back(resolved_path(file));
        CHECK(!paths.back().empty());
        history.remember(file);
    }
    CHECK(history.files().size() == 10);
    for (size_t i = 0; i < 10; ++i) CHECK(history.files()[i] == paths[11 - i]);

    history.remember(paths[4]);
    history.remember(paths[4]);
    history.remember(temp.file("missing.hgs"));
    CHECK(history.files().size() == 10);
    CHECK(history.files()[0] == paths[4] && history.files()[1] == paths[11]);
    CHECK(history.files()[7] == paths[5] && history.files()[8] == paths[3]);
    RecentFiles reopened;
    reopened.load(storage);
    CHECK(reopened.files() == history.files());
    reopened.clear();
    history.load(storage);
    CHECK(history.files().empty());

    // A damaged preferences file or read-only profile must not prevent opening a capture.
    std::ofstream(native_name(storage).c_str()) << "[false, 12, \"relative.hgs\", null]";
    history.load(storage);
    CHECK(history.files().empty());
    std::ofstream(native_name(storage).c_str()) << "[\"truncated";
    history.load(storage);
    CHECK(history.files().empty());
    history.remember(paths[0]);
    reopened.load(storage);
    CHECK(reopened.files().size() == 1 && reopened.files()[0] == paths[0]);
    history.load(paths[0] + "/recent-files.json");
    history.remember(paths[1]);
    CHECK(history.files().size() == 1 && history.files()[0] == paths[1]);
    return 0;
}
