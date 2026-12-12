// SCAF G-LOC experimental overlay. Never enabled without a fresh SGC1 packet.
// This prototype uses a wide head-locked quad; full stereo FOV must be checked in headset.
#pragma once
#include "scaf_gloc_wire.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <vector>
#include <winsock2.h>
#include <ws2tcpip.h>
#include <d3d11.h>
#pragma comment(lib, "Ws2_32.lib")

namespace scaf { namespace gloc {
class Receiver {
public:
    Receiver() {
        WSADATA wsa{};
        if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) return;
        winsock_ = true;
        sock_ = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
        if (sock_ == INVALID_SOCKET) return;
        u_long nonblocking = 1;
        if (ioctlsocket(sock_, FIONBIO, &nonblocking) != 0) return;
        sockaddr_in local{};
        local.sin_family = AF_INET;
        local.sin_port = htons(50504);
        local.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (bind(sock_, reinterpret_cast<const sockaddr*>(&local), sizeof(local)) != 0) return;
        ready_ = true;
    }
    ~Receiver() {
        if (sock_ != INVALID_SOCKET) closesocket(sock_);
        if (winsock_) WSACleanup();
    }
    Receiver(const Receiver&) = delete;
    Receiver& operator=(const Receiver&) = delete;

    float poll() {
        if (ready_) {
            for (int i = 0; i < 32; ++i) {
                std::array<char, 128> bytes{};
                sockaddr_in from{};
                int fromLength = sizeof(from);
                const int n = recvfrom(sock_, bytes.data(), static_cast<int>(bytes.size()), 0,
                                       reinterpret_cast<sockaddr*>(&from), &fromLength);
                if (n == SOCKET_ERROR) break;
                if (from.sin_family != AF_INET || from.sin_addr.s_addr != htonl(INADDR_LOOPBACK)) continue;
                Packet packet{};
                if (!parse(bytes.data(), static_cast<std::size_t>(n), packet)) continue;
                // Reject old/out-of-order datagrams while allowing 32-bit wraparound.
                if (hasSequence_ && static_cast<std::int32_t>(packet.sequence - lastSequence_) <= 0) continue;
                hasSequence_ = true;
                lastSequence_ = packet.sequence;
                state_.accept(packet, std::chrono::steady_clock::now());
            }
        }
        const float result = state_.opacity(std::chrono::steady_clock::now());
        if (result == 0.0f && hasSequence_) {
            // A sender restart after expiry may begin at a new sequence number.
            hasSequence_ = false;
        }
        return result;
    }
private:
    SOCKET sock_{INVALID_SOCKET};
    bool winsock_{false};
    bool ready_{false};
    bool hasSequence_{false};
    std::uint32_t lastSequence_{0};
    OpacityState state_{};
};

inline bool supportedPixelFormat(std::int64_t format) {
    return format == DXGI_FORMAT_R8G8B8A8_UNORM || format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB ||
           format == DXGI_FORMAT_B8G8R8A8_UNORM || format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB;
}

// 4-byte RGBA/BGRA black pixels; independent of channel ordering. Alpha is straight, not premultiplied.
// The center is clear at moderate intensities; at maximum it narrows to a small aperture.
inline void buildMask(std::vector<std::uint8_t>& pixels, int width, int height, float intensity) {
    const float strength = (std::max)(0.0f, (std::min)(1.0f, intensity));
    pixels.resize(static_cast<std::size_t>(width) * static_cast<std::size_t>(height) * 4);
    const float invX = 1.0f / (0.5f * static_cast<float>(width));
    const float invY = 1.0f / (0.5f * static_cast<float>(height));
    const float inner = 1.12f - 1.00f * strength;
    const float outer = inner + (0.22f - 0.12f * strength);
    for (int y = 0; y < height; ++y) {
        const float dy = (y + 0.5f - height * 0.5f) * invY;
        for (int x = 0; x < width; ++x) {
            const float dx = (x + 0.5f - width * 0.5f) * invX;
            const float r = std::sqrt(dx * dx + dy * dy);
            const float t = (std::max)(0.0f, (std::min)(1.0f, (r - inner) / (outer - inner)));
            const float smooth = t * t * (3.0f - 2.0f * t);
            const std::uint8_t a = static_cast<std::uint8_t>(std::lround(255.0f * strength * smooth));
            const std::size_t pixel = (static_cast<std::size_t>(y) * width + x) * 4;
            pixels[pixel] = pixels[pixel + 1] = pixels[pixel + 2] = 0;
            pixels[pixel + 3] = a;
        }
    }
}

inline void uploadMask(ID3D11DeviceContext* context, ID3D11Texture2D* surface,
                       int width, int height, float intensity) {
    // Prototype path: CPU-generated alpha, uploaded to the acquired D3D11 swapchain texture.
    // A pixel-shader implementation may replace this after headset profiling.
    std::vector<std::uint8_t> pixels;
    buildMask(pixels, width, height, intensity);
    context->UpdateSubresource(surface, 0, nullptr, pixels.data(), static_cast<UINT>(width * 4), 0);
}
}} // namespace scaf::gloc
