#pragma once

#include "document.h"
#include "display.h"
#include "recorder.h"
#include "recent_files.h"
#include <future>

namespace viewer {

void draw_trackball_guide(const hg::iRect &viewport, const Gesture &pointer, float dpi);

enum class Action { none, open, open_recent, sample, close, frame, reset, toggle_fly, optimize, export_hgs, export_ply, quit,
    locate_trainer, project_folder, training_output, recover_output, record, pause_recording, stop_recording,
    cancel_recording, show_recordings, show_saved_file };

struct TrainingDialog {
    TrainingRequest request;
    Trainer tool;
    ProjectInfo project;
    bool refresh = true, reprobe = true, details = false;
    std::shared_ptr<std::atomic<bool>> cancel;
    std::future<std::pair<Trainer, ProjectInfo>> check;

    ~TrainingDialog() { if (cancel) *cancel = true; }
    void update();
    void draw(Document &doc, Action &action, float dpi, bool open);
};

struct Interface {
    void set_scale(float scale);
    Action draw(Document &doc, hg::SceneGaussianSplatRenderContext &context, Recorder &recorder);

    hg::iRect viewport;
    Display display = Display::color;
    float background = 0.13f;
    float dpi = 1.f;
    bool inspector = true;
    bool inertia = true;
    bool export_ply = false;
    RecentFiles recent;
    std::string recent_path;
    TrainingDialog training;
};

} // namespace viewer
