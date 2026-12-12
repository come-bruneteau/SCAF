"""Prepare EXPERIMENTAL OpenXR G-LOC build; no DLL registration or GitHub mutation.

Run after unpacking SCAF Stage 1 and this Stage 2 patch into local SCAF root:
    python plugins/vr_hud/openxr/tools/prepare_gloc_build.py
Then build Release x64 in Visual Studio. Existing stable binaries are not overwritten.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from prepare_build import ROOT, VENDOR, apply_template, git, BuildPreparationError, UPSTREAM_COMMIT, UPSTREAM


def require_one(source: str, anchor: str) -> None:
    if source.count(anchor) != 1:
        raise BuildPreparationError(f"G-LOC anchor mismatch ({source.count(anchor)}): {anchor[:85]}")


def patch_gloc_layer(source: str) -> str:
    include = '#include "scaf_gloc_overlay.h"'
    if include in source:
        if source.count(include) != 1 or source.count('scaf::gloc::Receiver glocReceiver') != 1:
            raise BuildPreparationError('Partial G-LOC patch; inspect local vendor files')
        return source
    # Require the baseline SCAF patch to have been applied first.
    require_one(source, '#include "scaf_hud.h"')
    require_one(source, 'scaf::DrawHud(context1.Get(), rtv.Get(),')
    source = source.replace('#include "scaf_hud.h"', '#include "scaf_hud.h"\n' + include, 1)

    anchor = 'XrCompositionLayerQuad overlay{XR_TYPE_COMPOSITION_LAYER_QUAD};'
    require_one(source, anchor)
    source = source.replace(anchor, anchor + '''
            XrCompositionLayerQuad glocOverlay{XR_TYPE_COMPOSITION_LAYER_QUAD};
            // Receives only 16-byte SGC1 packets over localhost, never blocks xrEndFrame.
            static scaf::gloc::Receiver glocReceiver;
            const float glocIntensity = glocReceiver.poll();
            bool glocVisible = false;''', 1)

    anchor = '''compositionData->overlaySwapchain = composition->createSwapchain(
                        overlaySwapchainInfo, graphics::SwapchainMode::Write | graphics::SwapchainMode::Submit);'''
    require_one(source, anchor)
    source = source.replace(anchor, anchor + '''
                    // Separate alpha swapchain. Unsupported formats disable G-LOC gracefully.
                    if (scaf::gloc::supportedPixelFormat(overlaySwapchainInfo.format)) {
                        compositionData->glocSwapchain = composition->createSwapchain(
                            overlaySwapchainInfo, graphics::SwapchainMode::Write | graphics::SwapchainMode::Submit);
                    }''', 1)

    anchor = '''                // Append our overlay quad layer.
                layers.assign(chainFrameEndInfo.layers, chainFrameEndInfo.layers + chainFrameEndInfo.layerCount);'''
    require_one(source, anchor)
    addition = '''                // Experimental G-LOC wide head-locked alpha quad (after HUD in layer order).
                // It is NOT a calibrated per-eye projection: headset FOV coverage needs validation.
                if (glocIntensity > 0.001f && compositionData->glocSwapchain) {
                    const auto& glocInfo = compositionData->glocSwapchain->getInfoOnCompositionDevice();
                    graphics::ISwapchainImage* glocImage = compositionData->glocSwapchain->acquireImage();
                    ID3D11DeviceContext* glocContext =
                        composition->getCompositionDevice()->getNativeContext<graphics::D3D11>();
                    ID3D11Texture2D* glocSurface =
                        glocImage->getTextureForWrite()->getNativeTexture<graphics::D3D11>();
                    scaf::gloc::uploadMask(glocContext, glocSurface,
                                          static_cast<int>(glocInfo.width),
                                          static_cast<int>(glocInfo.height), glocIntensity);
                    compositionData->glocSwapchain->releaseImage();
                    compositionData->glocSwapchain->commitLastReleasedImage();
                    glocOverlay.layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
                    glocOverlay.subImage = compositionData->glocSwapchain->getSubImage();
                    glocOverlay.eyeVisibility = XR_EYE_VISIBILITY_BOTH;
                    glocOverlay.space = compositionData->viewSpace;
                    glocOverlay.pose = Pose::Translation({0.0f, 0.0f, -0.75f});
                    glocOverlay.size.width = 3.2f;
                    glocOverlay.size.height = 3.2f;
                    glocVisible = true;
                }

'''
    source = source.replace(anchor, addition + anchor, 1)
    anchor = 'layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&overlay));'
    require_one(source, anchor)
    source = source.replace(anchor, anchor + '''
                if (glocVisible) {
                    layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&glocOverlay));
                }''', 1)
    anchor = 'std::shared_ptr<graphics::ISwapchain> overlaySwapchain;'
    require_one(source, anchor)
    source = source.replace(anchor, anchor + '\n            std::shared_ptr<graphics::ISwapchain> glocSwapchain;', 1)
    return source


def main() -> None:
    if not (VENDOR / '.git').exists():
        raise SystemExit('Vendor checkout missing. First run: python plugins/vr_hud/openxr/tools/prepare_build.py')
    cpp = VENDOR / 'openxr-api-layer' / 'layer.cpp'
    template_header = VENDOR / 'openxr-api-layer' / 'scaf_gloc_overlay.h'
    template_wire = VENDOR / 'openxr-api-layer' / 'scaf_gloc_wire.h'
    # apply_template keeps the established HUD behavior and patches upstream anchors.
    apply_template(VENDOR, ROOT / 'src' / 'scaf_hud.h')
    original = cpp.read_text(encoding='utf-8-sig')
    updated = patch_gloc_layer(original)
    if updated != original:
        cpp.write_text(updated, encoding='utf-8', newline='')
    for source, target in [
        (ROOT / 'src' / 'scaf_gloc_overlay.h', template_header),
        (ROOT / 'src' / 'scaf_gloc_wire.h', template_wire),
    ]:
        if not source.is_file():
            raise SystemExit(f'Missing prerequisite: {source}')
        shutil.copy2(source, target)
    print('[SCAF] Experimental G-LOC native source prepared (NOT installed).')
    print('[SCAF] Build Release | x64 in Visual Studio, into an experimental output folder.')
    print('[SCAF] This is a wide-quad prototype; check stereo FOV coverage in the headset.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, BuildPreparationError) as exc:
        raise SystemExit(f'[SCAF] G-LOC preparation failed: {exc}') from exc
