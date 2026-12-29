#pragma once

#include <engine/render_pipeline.h>
#include <foundation/rect.h>
#include <chrono>
#include <memory>
#include <string>

namespace viewer {

struct RecordedView {
    hg::ViewState camera;
    float background, opacity;
};

enum class RecordingState { idle, recording, paused, replaying, saving, canceling };

class Recorder {
public:
    using Clock = std::chrono::steady_clock;
    using Time = Clock::time_point;
    static constexpr int fps = 30;

    Recorder();
    ~Recorder();
    RecordingState state() const;
    bool active() const { return bool(take); }
    bool capturing() const { return state() == RecordingState::recording || state() == RecordingState::paused; }
    bool exporting() const { return active() && !capturing(); }
    int width() const;
    int height() const;
    double seconds(Time now = Clock::now()) const;
    float progress() const;
    uint64_t repeats() const;

    bool deferred = false;
    std::string last_file, error;
    void start(const std::string &source, int width, int height, const std::string &directory = {});
    void pause(Time now = Clock::now());
    void stop(Time now = Clock::now());
    void cancel(const std::string &reason = {});

    // All GPU work stays on the application's render thread.
    hg::iRect preview(const hg::iRect &viewport);
    bgfx::FrameBufferHandle target() const;
    void prepare(RecordedView &view, Time now = Clock::now());
    void capture(bgfx::ViewId &next);
    bool poll(uint32_t frame);

private:
    struct Take;
    std::unique_ptr<Take> take;
};

std::string recordings_directory();
bool open_recordings_folder(const std::string &path);

} // namespace viewer
