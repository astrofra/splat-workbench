#include "recorder.h"
#include "video.h"
#include "work_directory.h"

#include <engine/dear_imgui.h>
#include <foundation/dir.h>
#include <foundation/file.h>
#include <foundation/path_tools.h>
#include <foundation/string.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <ctime>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <vector>

#ifdef _WIN32
#include <windows.h>
#include <shellapi.h>
#else
#include <cerrno>
#include <crt_externs.h>
#include <spawn.h>
#include <sys/wait.h>
#endif

namespace viewer {
namespace {

using Clock = Recorder::Clock;
using Time = Recorder::Time;
using State = RecordingState;

int64_t millis() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now().time_since_epoch()).count();
}

uint64_t frame_count(Clock::duration elapsed, bool round_up) {
    const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count();
    return (uint64_t(std::max<int64_t>(ns, 0)) * Recorder::fps + (round_up ? 999999999 : 0)) / 1000000000;
}

std::string destination(const std::string &dir, const std::string &source) {
    if (dir.empty() || !hg::IsPathAbsolute(dir) || (!hg::IsDir(dir.c_str()) && !hg::MkTree(dir.c_str(), 0700)))
        throw std::runtime_error("Cannot create the recording folder. Check access to Documents.\n" + dir);
    const auto now = std::time(nullptr);
    std::tm local{};
#ifdef _WIN32
    localtime_s(&local, &now);
#else
    localtime_r(&now, &local);
#endif
    char stamp[32];
    std::strftime(stamp, sizeof(stamp), "%Y-%m-%d_%H-%M-%S", &local);
    auto name = hg::CleanFileName(hg::GetFileName(source));
    if (name.empty() || name.size() > 140) name = "Capture";
    const auto stem = hg::PathJoin(dir, name + "-" + stamp);
    auto path = stem + ".mp4";
    for (unsigned i = 2; hg::Exists(path.c_str()); ++i) path = stem + "-" + std::to_string(i) + ".mp4";
    return path;
}

struct Sample {
    uint64_t index;
    RecordedView view;
};

struct Slot {
    bgfx::TextureHandle texture = BGFX_INVALID_HANDLE;
    std::vector<uint8_t> pixels;
    uint32_t ready = 0;
    uint64_t index = 0;
};

} // namespace

std::string recordings_directory() {
    auto documents = hg::GetUserFolder();
    if (documents.empty()) return {};
#ifdef __APPLE__
    // On Windows HARFANG already returns the redirected Documents known folder.
    documents = hg::PathJoin(documents, "Documents");
#endif
    return hg::PathJoin(documents, "Splat Workbench", "Recordings");
}

bool open_output_folder(const std::string &path) {
    const auto folder = path.empty() ? recordings_directory() : hg::GetFilePath(path);
    if (folder.empty()) return false;
    if (!hg::IsDir(folder.c_str()) && (!path.empty() || !hg::MkTree(folder.c_str(), 0700))) return false;
#ifdef _WIN32
    return reinterpret_cast<INT_PTR>(ShellExecuteW(nullptr, L"open", hg::utf8_to_wchar(folder).c_str(),
        nullptr, nullptr, SW_SHOWNORMAL)) > 32;
#else
    char program[] = "/usr/bin/open";
    char reveal[] = "-R";
    char *args[] = {program, const_cast<char *>(folder.c_str()), nullptr, nullptr};
    if (!path.empty() && hg::IsFile(path.c_str())) {
        args[1] = reveal;
        args[2] = const_cast<char *>(path.c_str());
    }
    pid_t pid;
    if (posix_spawn(&pid, program, nullptr, nullptr, args, *_NSGetEnviron())) return false;
    int status;
    pid_t rc;
    do { rc = waitpid(pid, &status, 0); } while (rc < 0 && errno == EINTR);
    return rc > 0 && WIFEXITED(status) && WEXITSTATUS(status) == 0;
#endif
}

struct Recorder::Take {
    const int w, h;
    const bool deferred;
    const std::string path;
    WorkDirectory stage;
    Video video;
    hg::FrameBuffer framebuffer;
    State state = State::recording;
    Time resumed;
    Clock::duration elapsed{};
    std::vector<Sample> samples;
    size_t replay = 0;
    uint64_t next_index = 0, total = 0;
    bool requested = false;
    uint64_t request_index = 0;

    // One bounded ring spans GPU readback, the FFmpeg queue and the last picture
    // held for repeats. Only the renderer submits, only the writer releases.
    std::array<Slot, 4> slots;
    uint64_t submitted = 0, completed = 0;
    std::atomic<uint64_t> released{0}, written{0}, repeated{0};
    std::mutex mutex;
    std::condition_variable changed;
    uint64_t available = 0, finish_at = 0;
    std::atomic<bool> canceled{false}, done{false};
    std::atomic<int64_t> deadline{0};
    std::string writer_error;
    std::thread writer;

    Take(int width, int height, bool later, const std::string &file)
        : w(width), h(height), deferred(later), path(file), stage(hg::GetFilePath(file)),
          video(stage.file("recording.mp4"), w, h, fps) {}

    void init() {
        framebuffer = hg::CreateFrameBuffer(w, h, bgfx::TextureFormat::RGBA8, bgfx::TextureFormat::D32F, 1, "Recording");
        if (!bgfx::isValid(framebuffer.handle)) throw std::runtime_error("Cannot create the recording framebuffer.");
        for (auto &slot : slots) {
            slot.texture = bgfx::createTexture2D(uint16_t(w), uint16_t(h), false, 1, bgfx::TextureFormat::RGBA8,
                BGFX_TEXTURE_BLIT_DST | BGFX_TEXTURE_READ_BACK);
            if (!bgfx::isValid(slot.texture)) throw std::runtime_error("Cannot create a recording readback texture.");
            slot.pixels.resize(size_t(w) * h * 4);
        }
        writer = std::thread(&Take::encode, this);
        resumed = Clock::now();
    }

    Clock::duration duration(Time now) const {
        return elapsed + (state == State::recording ? now - resumed : Clock::duration::zero());
    }

    void write(const Slot &slot) {
        deadline = millis() + 10000;
        video.write_frame(slot.pixels.data(), slot.pixels.size());
        deadline = 0;
        ++written;
    }

    void encode() {
        try {
            uint64_t consumed = 0;
            for (;;) {
                std::unique_lock<std::mutex> lock(mutex);
                changed.wait(lock, [&] { return canceled || consumed < available || finish_at; });
                if (canceled) break;
                const bool finish = consumed == available && finish_at;
                const auto until = finish ? finish_at : slots[consumed % slots.size()].index;
                lock.unlock();

                if (!consumed && until) throw std::runtime_error("No frame was captured.");
                while (!canceled && written < until) {
                    write(slots[(consumed - 1) % slots.size()]);
                    ++repeated;
                }
                if (canceled) break;
                if (finish) {
                    deadline = millis() + 30000;
                    video.finish();
                    deadline = 0;
                    break;
                }
                write(slots[consumed % slots.size()]);
                // Retain the newest picture until we know the timestamp of its successor.
                released = consumed++;
            }
        } catch (const std::exception &e) {
            writer_error = e.what();
            video.abort();
        }
        done = true;
    }

    void abort() {
        {
            std::lock_guard<std::mutex> lock(mutex);
            canceled = true;
        }
        changed.notify_one();
        video.abort();
    }

    ~Take() {
        if (!done) abort();
        if (writer.joinable()) writer.join();
        for (auto &slot : slots) if (bgfx::isValid(slot.texture)) bgfx::destroy(slot.texture);
        if (bgfx::isValid(framebuffer.handle)) hg::DestroyFrameBuffer(framebuffer);
    }
};

Recorder::Recorder() = default;
Recorder::~Recorder() {
    if (!take) return;
    cancel();
    // bgfx owns the readback destinations until the reported frame retires.
    while (take) poll(bgfx::frame());
}

RecordingState Recorder::state() const { return take ? take->state : State::idle; }
int Recorder::width() const { return take ? take->w : 0; }
int Recorder::height() const { return take ? take->h : 0; }
double Recorder::seconds(Time now) const { return take ? std::chrono::duration<double>(take->duration(now)).count() : 0.; }
float Recorder::progress() const { return take && take->total ? float(take->written) / take->total : 0.f; }
uint64_t Recorder::repeats() const { return take ? take->repeated.load() : 0; }

void Recorder::start(const std::string &source, int w, int h, const std::string &directory) {
    if (active()) return;
    error.clear();
    try {
        const auto *caps = bgfx::getCaps();
        const uint64_t required = BGFX_CAPS_TEXTURE_BLIT | BGFX_CAPS_TEXTURE_READ_BACK;
        if (w < 2 || h < 2 || std::max(w, h) > int(caps->limits.maxTextureSize) ||
            (caps->supported & required) != required ||
            !(caps->formats[bgfx::TextureFormat::RGBA8] & BGFX_CAPS_FORMAT_TEXTURE_FRAMEBUFFER))
            throw std::runtime_error("The GPU cannot record a viewport of this size.");
        auto file = destination(directory.empty() ? recordings_directory() : directory, source);
        auto next = std::make_unique<Take>(w, h, deferred, file);
        next->init();
        take = std::move(next);
    } catch (const std::exception &e) {
        error = e.what();
    }
}

void Recorder::pause(Time now) {
    if (!capturing()) return;
    if (state() == State::paused) {
        take->resumed = now;
        take->state = State::recording;
    } else {
        take->elapsed = take->duration(now);
        take->state = State::paused;
    }
}

void Recorder::stop(Time now) {
    if (!capturing()) return;
    auto &t = *take;
    t.elapsed = t.duration(now);
    t.total = std::max<uint64_t>(1, std::max(t.next_index, frame_count(t.elapsed, true)));
    t.state = t.deferred && !t.samples.empty() ? State::replaying : State::saving;
}

void Recorder::cancel(const std::string &reason) {
    if (!take || state() == State::canceling) return;
    error = reason;
    take->state = State::canceling;
    take->abort();
}

hg::iRect Recorder::preview(const hg::iRect &viewport) {
    if (!take || hg::GetWidth(viewport) < 1 || hg::GetHeight(viewport) < 1) return viewport;
    const auto &t = *take;
    const int w = hg::GetWidth(viewport), h = hg::GetHeight(viewport);
    const float scale = std::min(float(w) / t.w, float(h) / t.h);
    const int pw = std::max(1, int(std::round(scale * t.w))), ph = std::max(1, int(std::round(scale * t.h)));
    const int x = viewport.sx + (w - pw) / 2, y = viewport.sy + (h - ph) / 2;
    auto *draw = ImGui::GetBackgroundDrawList();
    draw->AddRectFilled({float(viewport.sx), float(viewport.sy)}, {float(viewport.ex), float(viewport.ey)}, IM_COL32(12, 14, 17, 255));
    ImGui::AddImage(draw, hg::GetColorTexture(take->framebuffer), 0, 0, {float(x), float(y)}, {float(x + pw), float(y + ph)});
    return {x, y, x + pw, y + ph};
}

bgfx::FrameBufferHandle Recorder::target() const { return take ? take->framebuffer.handle : hg::FrameBuffer{}.handle; }

void Recorder::prepare(RecordedView &view, Time now) {
    if (!take) return;
    auto &t = *take;
    t.requested = false;
    const bool space = t.submitted - t.released < t.slots.size();
    if (state() == State::replaying) {
        const auto &sample = t.samples[t.replay];
        view = sample.view;
        if (space) {
            t.request_index = sample.index;
            t.requested = true;
        }
    } else if (state() == State::recording) {
        const auto index = t.next_index ? frame_count(t.duration(now), false) : 0;
        if (index < t.next_index) return;
        if (t.deferred) {
            try { t.samples.push_back({index, view}); }
            catch (const std::bad_alloc &) { cancel("Not enough memory to record the camera path."); return; }
        } else if (space) {
            t.request_index = index;
            t.requested = true;
        } else return;
        t.next_index = index + 1;
    }
}

void Recorder::capture(bgfx::ViewId &next) {
    if (!take || !take->requested || state() == State::canceling) return;
    auto &t = *take;
    auto &slot = t.slots[t.submitted % t.slots.size()];
    slot.index = t.request_index;
    bgfx::blit(next++, slot.texture, 0, 0, hg::GetColorTexture(t.framebuffer).handle);
    slot.ready = bgfx::readTexture(slot.texture, slot.pixels.data());
    if (slot.ready == UINT32_MAX) {
        cancel("GPU readback failed while recording.");
        return;
    }
    ++t.submitted;
    if (t.state == State::replaying && ++t.replay == t.samples.size()) t.state = State::saving;
}

bool Recorder::poll(uint32_t frame) {
    if (!take) return false;
    auto &t = *take;
    const auto deadline = t.deadline.load();
    if (deadline && millis() > deadline) cancel("FFmpeg stopped responding. Try a smaller viewport.");
    const auto before = t.completed;
    while (t.completed < t.submitted && int32_t(frame - t.slots[t.completed % t.slots.size()].ready) >= 0)
        ++t.completed;
    const bool drained = t.completed == t.submitted;
    if (before != t.completed || (state() == State::saving && drained)) {
        {
            std::lock_guard<std::mutex> lock(t.mutex);
            t.available = t.completed;
            if (state() == State::saving && drained) t.finish_at = t.total;
        }
        t.changed.notify_one();
    }
    if (!t.done) return false;
    if (!t.writer_error.empty() && state() != State::canceling) cancel(t.writer_error);
    if (!drained) return false;
    if (state() == State::saving) {
        if (publish(t.stage.file("recording.mp4"), t.path)) last_file = t.path;
        else {
            error = "Cannot publish the video. Your finished MP4 is at:\n" + t.stage.file("recording.mp4");
            t.stage.path.clear();
        }
    }
    take.reset();
    return true;
}

} // namespace viewer
