// SCAF G-LOC experimental SGC1 payload, independent of stable SHD3.
// This header does not register a layer, open sockets or render anything.
#pragma once

#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>

namespace scaf { namespace gloc {

#pragma pack(push, 1)
struct Packet {
    char magic[4];
    std::uint32_t sequence;
    float intensity;
    std::uint32_t flags;
};
#pragma pack(pop)
static_assert(sizeof(Packet) == 16, "SGC1 wire size");
constexpr std::uint32_t kActive = 1u;
constexpr auto kTimeout = std::chrono::milliseconds(500);

inline bool parse(const void* data, std::size_t length, Packet& out) {
    if (!data || length != sizeof(Packet)) return false;
    std::memcpy(&out, data, sizeof(out));
    return std::memcmp(out.magic, "SGC1", 4) == 0 &&
           (out.flags & ~kActive) == 0 &&
           std::isfinite(out.intensity) &&
           out.intensity >= 0.0f && out.intensity <= 1.0f;
}

class OpacityState {
public:
    void accept(const Packet& packet, std::chrono::steady_clock::time_point now) {
        intensity_ = (packet.flags & kActive) ? packet.intensity : 0.0f;
        active_ = (packet.flags & kActive) != 0;
        last_ = now;
    }
    float opacity(std::chrono::steady_clock::time_point now) const {
        if (!active_ || now < last_ || now - last_ > kTimeout) return 0.0f;
        return intensity_;
    }
    void clear() { active_ = false; intensity_ = 0.0f; }
private:
    bool active_{false};
    float intensity_{0.0f};
    std::chrono::steady_clock::time_point last_{};
};

}} // namespace scaf::gloc
