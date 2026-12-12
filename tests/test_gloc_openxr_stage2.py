"""Pure-Python contract tests; cannot replace a Windows C++ build or Quest 3 validation."""
import importlib.util
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
MOD = ROOT / "plugins/vr_hud/openxr/tools/prepare_gloc_build.py"
HEADER = ROOT / "plugins/vr_hud/openxr/src/scaf_gloc_overlay.h"


def load_patch():
    stub = types.ModuleType("prepare_build")
    stub.ROOT = MOD.parent.parent
    stub.VENDOR = stub.ROOT / 'vendor' / 'OpenXR-Layer-Template'
    stub.apply_template = lambda *_: None
    stub.git = lambda *_: ''
    stub.BuildPreparationError = type('BuildPreparationError', (RuntimeError,), {})
    stub.UPSTREAM_COMMIT = 'pinned'
    stub.UPSTREAM = 'upstream'
    old = sys.modules.get('prepare_build')
    sys.modules['prepare_build'] = stub
    try:
        spec = importlib.util.spec_from_file_location('scaf_gloc_prepare_test', MOD)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        if old is None:
            sys.modules.pop('prepare_build', None)
        else:
            sys.modules['prepare_build'] = old
    return mod


FIXTURE = '''#include "scaf_hud.h"
XrCompositionLayerQuad overlay{XR_TYPE_COMPOSITION_LAYER_QUAD};
compositionData->overlaySwapchain = composition->createSwapchain(
                        overlaySwapchainInfo, graphics::SwapchainMode::Write | graphics::SwapchainMode::Submit);
scaf::DrawHud(context1.Get(), rtv.Get(), width, height);
                // Append our overlay quad layer.
                layers.assign(chainFrameEndInfo.layers, chainFrameEndInfo.layers + chainFrameEndInfo.layerCount);
layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&overlay));
std::shared_ptr<graphics::ISwapchain> overlaySwapchain;
'''


class Stage2Tests(unittest.TestCase):
    def test_patch_insertions(self):
        mod = load_patch()
        output = mod.patch_gloc_layer(FIXTURE)
        self.assertIn('glocOverlay.eyeVisibility = XR_EYE_VISIBILITY_BOTH', output)
        self.assertIn('glocOverlay.space = compositionData->viewSpace;', output)
        self.assertIn('if (glocVisible)', output)
        self.assertIn('glocIntensity > 0.001f', output)
        self.assertIn('glocSwapchain', output)

    def test_patch_idempotent(self):
        mod = load_patch()
        once = mod.patch_gloc_layer(FIXTURE)
        self.assertEqual(mod.patch_gloc_layer(once), once)

    def test_anchor_fail_closed(self):
        mod = load_patch()
        with self.assertRaises(mod.BuildPreparationError):
            mod.patch_gloc_layer('not the expected upstream SCAF file')

    def test_receiver_local_and_timeout(self):
        text = HEADER.read_text(encoding='utf-8')
        self.assertIn('htons(50504)', text)
        self.assertIn('htonl(INADDR_LOOPBACK)', text)
        self.assertIn('from.sin_addr.s_addr != htonl(INADDR_LOOPBACK)', text)
        self.assertIn('state_.opacity(std::chrono::steady_clock::now())', text)

    def test_stereo_layer_and_alpha(self):
        text = MOD.read_text(encoding='utf-8')
        self.assertIn('XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT', text)
        self.assertIn('XR_EYE_VISIBILITY_BOTH', text)
        self.assertIn('layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&glocOverlay))', text)


if __name__ == '__main__':
    unittest.main()
