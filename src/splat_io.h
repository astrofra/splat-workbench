#pragma once

#include <engine/gaussian_splat_data.h>
#include <atomic>

namespace viewer {

bool is_binary_splat(const std::string &path);
hg::GaussianSplatAxes parse_splat_axes(const std::string &path, const std::string &value);
const char *splat_axes_name(hg::GaussianSplatAxes axes);
hg::GaussianSplatData read_splats(const std::string &path, hg::GaussianSplatAxes axes = hg::GaussianSplatAxes::RDF);
void write_hgs(const hg::GaussianSplatData &data, const std::string &path, bool quantized);
void write_ply(const hg::GaussianSplatData &data, const std::string &path, const std::atomic<bool> &canceled);
void select_splats(hg::GaussianSplatData &data, uint32_t count, uint32_t degree);

} // namespace viewer
