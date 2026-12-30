// Native reconstruction worker. All intermediate files live in the private
// working directory created by Workbench, so cancellation can discard them.
#include <colmap/controllers/feature_extraction.h>
#include <colmap/controllers/feature_matching.h>
#include <colmap/controllers/incremental_pipeline.h>
#include <colmap/controllers/undistorters.h>
#include <colmap/scene/database.h>
#include <colmap/scene/reconstruction_manager.h>
#include <colmap/util/logging.h>
#include <colmap/util/oiio_utils.h>
#include <colmap/util/version.h>
#include <json.hpp>

#include <algorithm>
#include <cctype>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <set>
#include <stdexcept>
#include <vector>

namespace {
namespace fs = std::filesystem;
using Json = nlohmann::json;
using Names = std::vector<std::string>;
const fs::path database = "features.db", project = "project";

Names select_images(const fs::path &root, size_t stride) {
    Names files, selected;
    for (const auto &entry : fs::directory_iterator(root)) {
        auto ext = entry.path().extension().u8string();
        std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char ch) { return std::tolower(ch); });
        if ((ext != ".jpg" && ext != ".jpeg" && ext != ".png") || !entry.is_regular_file()) continue;
        if (fs::canonical(entry.path()).parent_path() != root)
            throw std::runtime_error("An input image resolves outside the sequence.");
        files.push_back(entry.path().filename().u8string());
    }
    std::sort(files.begin(), files.end());
    if (!stride) throw std::runtime_error("Invalid image stride.");
    for (size_t i = 0; i < files.size(); i += stride) selected.push_back(files[i]);
    if (selected.size() < 3)
        throw std::runtime_error("Provide at least three overlapping JPEG or PNG views after subsampling.");
    return selected;
}

void run(std::unique_ptr<colmap::Thread> worker) {
    worker->Start();
    worker->Wait();
}

void match(const fs::path &root, const Names &names, const Json &options, int threads, bool gpu) {
    colmap::ImageReaderOptions reader;
    reader.image_path = root;
    reader.image_names = names;
    reader.single_camera = options.at("shared_camera").get<bool>();
    reader.single_camera_per_image = !reader.single_camera;
    if (options.contains("intrinsics")) {
        reader.camera_model = "PINHOLE";
        for (const auto &param : options.at("intrinsics")) {
            if (!reader.camera_params.empty()) reader.camera_params += ',';
            reader.camera_params += param.dump();
        }
    }
    colmap::FeatureExtractionOptions extraction;
    extraction.max_image_size = options.at("max_image_size").get<int>();
    extraction.num_threads = threads;
    extraction.use_gpu = gpu;
    reader.as_rgb = extraction.RequiresRGB();
    run(colmap::CreateFeatureExtractorController(database, reader, extraction));

    colmap::FeatureMatchingOptions matching;
    matching.num_threads = threads;
    matching.use_gpu = gpu;
    if (options.at("matching") == "sequential") {
        colmap::SequentialPairingOptions pairs;
        pairs.overlap = options.at("overlap").get<int>();
        run(colmap::CreateSequentialFeatureMatcher(pairs, matching, {}, database));
    } else {
        run(colmap::CreateExhaustiveFeatureMatcher({}, matching, {}, database));
    }
}

// Keep both sets in the same coordinate system. DeRegisterFrame also removes
// observations and points which no longer have enough views in that set.
std::set<std::string> split_validation(const Names &registered, size_t stride) {
    std::set<std::string> held;
    for (size_t i = stride - 1; i < registered.size(); i += stride) held.insert(registered[i]);
    if (held.empty() || registered.size() - held.size() < 3)
        throw std::runtime_error("validation_stride needs at least one held-out and three training views.");
    colmap::Reconstruction training;
    training.Read(project / "sparse");
    colmap::Reconstruction validation(training);
    const auto dest = project / "validation";
    fs::create_directories(dest / "sparse");
    fs::create_directory(dest / "images");
    for (auto id : training.RegImageIds()) {
        const auto &image = training.Image(id);
        if (held.count(image.Name())) {
            const auto file = fs::u8path(image.Name());
            fs::rename(project / "images" / file, dest / "images" / file);
            training.DeRegisterFrame(image.FrameId());
        } else {
            validation.DeRegisterFrame(image.FrameId());
        }
    }
    if (!training.NumPoints3D()) throw std::runtime_error("No training points left after the validation split.");
    training.Write(project / "sparse");
    validation.Write(dest / "sparse");
    return held;
}

void save_report(const Json &stats) {
    std::ofstream out("sfm.json", std::ios::binary);
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out << stats.dump() << '\n';
    out.close();
}

void reconstruct(const Json &request) {
    const auto root = fs::canonical(fs::u8path(request.at("images").get<std::string>()));
    const auto &options = request.at("sfm");
    const auto names = select_images(root, options.at("stride").get<size_t>());
    const auto threads = options.at("threads").get<int>();
#ifdef COLMAP_CUDA_ENABLED
    const bool gpu = !request.at("cpu").get<bool>();
#else
    const bool gpu = false;
#endif
    match(root, names, options, threads, gpu);

    auto settings = std::make_shared<colmap::IncrementalPipelineOptions>();
    settings->image_path = root;
    settings->num_threads = threads;
    settings->random_seed = 0;
    settings->min_model_size = int(std::min<size_t>(10, names.size()));
    settings->ba_refine_focal_length = !options.contains("intrinsics");
    auto models = std::make_shared<colmap::ReconstructionManager>();
    colmap::IncrementalPipeline(settings, colmap::Database::Open(database), models).Run();
    if (!models->Size())
        throw std::runtime_error("No reconstruction. Check overlap, texture, camera translation and scene motion.");
    auto best = models->Get(0);
    auto rank = [](const colmap::Reconstruction &m) { return std::make_pair(m.NumRegImages(), m.NumPoints3D()); };
    for (size_t i = 1; i < models->Size(); ++i)
        if (rank(*models->Get(i)) > rank(*best)) best = models->Get(i);

    Names registered, skipped;
    for (auto id : best->RegImageIds()) registered.push_back(best->Image(id).Name());
    std::sort(registered.begin(), registered.end());
    std::set_difference(names.begin(), names.end(), registered.begin(), registered.end(), std::back_inserter(skipped));
    const auto error = best->ComputeMeanReprojectionError();
    if (!std::isfinite(error)) throw std::runtime_error("Non-finite reprojection error.");
    Json stats = {{"version", COLMAP_RELEASE}, {"features_device", gpu ? "CUDA" : "CPU"},
        {"images", names.size()}, {"registered", registered.size()}, {"registered_fraction", double(registered.size()) / names.size()},
        {"unregistered", skipped}, {"models", models->Size()}, {"points", best->NumPoints3D()}, {"reprojection_error_px", error}};
    save_report(stats);
    if (registered.size() < 3 || !best->NumPoints3D())
        throw std::runtime_error("Insufficient registered views or sparse points.");
    colmap::COLMAPUndistorter::Options output;
    output.image_ids = best->RegImageIds();
    output.num_threads = threads;
    fs::create_directory(project);
    colmap::COLMAPUndistorter(output, {}, *best, root, project).Run();
    for (const auto &name : registered)
        if (!fs::is_regular_file(project / "images" / fs::u8path(name)))
            throw std::runtime_error("Undistortion failed for " + name);
    if (options.contains("validation_stride")) {
        stats["validation_images"] = split_validation(registered, options.at("validation_stride").get<size_t>());
        save_report(stats);
    }
}
} // namespace

int main(int argc, char **argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--version") {
            std::cout << colmap::GetVersionInfo() << '\n';
            return 0;
        }
        colmap::InitializeGlog(argv);
        // The parent captures stderr in the job's sfm.log. Do not leave glog
        // files containing capture names in the user's temporary directory.
        FLAGS_logtostderr = true;
        colmap::EnsureOpenImageIOInitialized();
        std::ifstream input("request.json", std::ios::binary);
        if (!input || fs::exists(database) || fs::exists(project))
            throw std::runtime_error("Run the reconstruction worker in a new Workbench job directory.");
        reconstruct(Json::parse(input));
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "Reconstruction failed: " << error.what() << '\n';
        return 1;
    }
}
