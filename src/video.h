#pragma once

#include <cstddef>
#include <cstdint>
#include <mutex>
#include <string>

namespace viewer {

// Writes block. The interactive recorder calls write_frame and finish from its worker thread.
class Video {
public:
    Video(const std::string &output, int width, int height, int fps);
    ~Video();
    Video(const Video &) = delete;
    Video &operator=(const Video &) = delete;
    void write_frame(const uint8_t *rgba, size_t size);
    void finish();
    // Safe to call from the UI while the writer is blocked in a pipe or waiting for exit.
    void abort();

private:
#ifdef _WIN32
    void *input = nullptr, *process = nullptr;
#else
    int input = -1, process = -1;
#endif
    std::string file;
    std::mutex process_lock;
    bool close_pipe();
};

} // namespace viewer
