#!/usr/bin/env python3
"""Patch totk-pc-recomp for native Linux NGX DLSS-G and default-on RTAO/RTGI."""
from pathlib import Path
import re


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if new in text:
        return
    if old not in text:
        raise RuntimeError(f"Expected snippet not found in {path}:\n{old[:200]}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def patch_rtao_default() -> None:
    replace_once(
        Path("runtime/cfg.c"),
        '{"RTAO_EXPERIMENTAL", "0", "0|1", RESTART},',
        '{"RTAO_EXPERIMENTAL", "1", "0|1", RESTART},',
    )


def patch_vk_dlssg_linux_guard() -> None:
    p = Path("runtime/vk_dlssg.cpp")
    replace_once(
        p,
        'extern "C" int vk_dlssg_wanted(void) {\n'
        '    if (g_wanted < 0) g_wanted = !strcmp(cfg_value("TOTK_FRAME_GEN"), "dlssg");\n'
        '    return g_wanted;\n'
        '}',
        'extern "C" int vk_dlssg_wanted(void) {\n'
        '#ifdef _WIN32\n'
        '    if (g_wanted < 0) g_wanted = !strcmp(cfg_value("TOTK_FRAME_GEN"), "dlssg");\n'
        '    return g_wanted;\n'
        '#else\n'
        '    return 0;\n'
        '#endif\n'
        '}',
    )


def patch_vk_fg_h() -> None:
    replace_once(
        Path("runtime/vk_fg.h"),
        "typedef enum { VK_FG_OFF, VK_FG_FSR3 } VkFgEngine;",
        "typedef enum { VK_FG_OFF, VK_FG_FSR3, VK_FG_DLSSG } VkFgEngine;",
    )


def patch_vk_dlaa_h() -> None:
    p = Path("runtime/vk_dlaa.h")
    addition = """
#ifndef _WIN32
typedef struct VkNgxDlssgEval {
    VkImage backbuffer, depth, mv, hudless, output;
    VkImageView backbuffer_view, depth_view, mv_view, hudless_view, output_view;
    VkFormat color_fmt;
    uint32_t w, h, rw, rh;
    float jx, jy, near_m, far_m, fov_y;
    float pos[3], up[3], right[3], fwd[3];
    int inverted, reset, hdr;
} VkNgxDlssgEval;
int vk_ngx_dlssg_available(void);
void *vk_ngx_dlssg_create(VkCommandBuffer cb, uint32_t w, uint32_t h, VkFormat fmt);
int vk_ngx_dlssg_eval(VkCommandBuffer cb, void *handle, const VkNgxDlssgEval *e);
void vk_ngx_dlssg_release(void *handle);
#endif
"""
    text = p.read_text(encoding="utf-8")
    if "vk_ngx_dlssg_available" not in text:
        p.write_text(text + addition, encoding="utf-8")


def patch_vk_dlaa_c() -> None:
    p = Path("runtime/vk_dlaa.c")
    replace_once(
        p,
        "#define NGX_FEATURE_SUPERSAMPLING 1",
        "#define NGX_FEATURE_SUPERSAMPLING 1\n#define NGX_FEATURE_FRAMEGENERATION 11",
    )
    replace_once(
        p,
        "    int tried, loaded, available;",
        "    int tried, loaded, available, fg_available;",
    )
    replace_once(
        p,
        "int vk_dlaa_wanted(void) {\n"
        "    static int wanted = -1;\n"
        "    if (wanted < 0) wanted = vk_upscaler_engine() == UPSCALER_DLSS;\n"
        "    return wanted;\n"
        "}",
        "int vk_dlaa_wanted(void) {\n"
        "    static int wanted = -1;\n"
        "    if (wanted < 0) wanted = vk_upscaler_engine() == UPSCALER_DLSS;\n"
        "    return wanted;\n"
        "}\n"
        "static int ngx_wanted(void) {\n"
        "#ifndef _WIN32\n"
        "    return vk_dlaa_wanted() || vk_fg_engine() == VK_FG_DLSSG;\n"
        "#else\n"
        "    return vk_dlaa_wanted();\n"
        "#endif\n"
        "}",
    )
    replace_once(
        p,
        "    if (!vk_dlaa_wanted() || !core_load() || !NGX_OK(N.req_ext(&ni, &ie, &nd, &de))) return;",
        "    if (!ngx_wanted() || !core_load() || !NGX_OK(N.req_ext(&ni, &ie, &nd, &de))) return;",
    )
    # Second occurrence in vk_dlaa_device_exts
    replace_once(
        p,
        "    if (!vk_dlaa_wanted() || !core_load() || !NGX_OK(N.req_ext(&ni, &ie, &nd, &de))) return;",
        "    if (!ngx_wanted() || !core_load() || !NGX_OK(N.req_ext(&ni, &ie, &nd, &de))) return;",
    )
    replace_once(
        p,
        "    if (!vk_dlaa_wanted() || !core_load()) return;",
        "    if (!ngx_wanted() || !core_load()) return;",
    )
    replace_once(
        p,
        '        p_geti(caps, "SuperSampling.Available", &avail);\n'
        '        p_geti(caps, "SuperSampling.NeedsUpdatedDriver", &driver);\n'
        '    }\n'
        '    N.available = avail != 0;',
        '        p_geti(caps, "SuperSampling.Available", &avail);\n'
        '        p_geti(caps, "SuperSampling.NeedsUpdatedDriver", &driver);\n'
        '#ifndef _WIN32\n'
        '        int fg_avail = 0;\n'
        '        p_geti(caps, "FrameGeneration.Available", &fg_avail);\n'
        '        N.fg_available = fg_avail != 0;\n'
        '        rt_log("dlssg: Linux NGX FrameGeneration %s", N.fg_available ? "available" : "NOT available (is libnvidia-ngx-dlssg.so.<version> next to totk?)");\n'
        '#endif\n'
        '    }\n'
        '    N.available = avail != 0;',
    )
    ngx_dlssg_impl = """
#ifndef _WIN32
int vk_ngx_dlssg_available(void) { return N.loaded && N.fg_available; }

static NgxResourceVK ngx_img_res(VkImage img, VkImageView view, VkFormat fmt, uint32_t w, uint32_t h,
                                 VkImageAspectFlags aspect, _Bool rw) {
    NgxResourceVK r;
    memset(&r, 0, sizeof r);
    r.r.img.view = view;
    r.r.img.image = img;
    r.r.img.range = (VkImageSubresourceRange){aspect, 0, 1, 0, 1};
    r.r.img.format = fmt;
    r.r.img.width = w;
    r.r.img.height = h;
    r.type = 0;
    r.rw = rw;
    return r;
}

void *vk_ngx_dlssg_create(VkCommandBuffer cb, uint32_t w, uint32_t h, VkFormat fmt) {
    if (!vk_ngx_dlssg_available()) return NULL;
    NgxParam *p = NULL;
    if (!NGX_OK(N.alloc_params(&p)) || !p) return NULL;
    p_setu(p, "CreationNodeMask", 1u);
    p_setu(p, "VisibilityNodeMask", 1u);
    p_setu(p, "Width", w);
    p_setu(p, "Height", h);
    p_setu(p, "DLSSG.Width", w);
    p_setu(p, "DLSSG.Height", h);
    p_setu(p, "DLSSG.BackbufferFormat", (unsigned)fmt);
    p_setu(p, "DLSSG.DynamicResolution", 1u);
    NgxHandle *hnd = NULL;
    NgxResult r = N.create(cb, NGX_FEATURE_FRAMEGENERATION, p, &hnd);
    if (N.destroy_params) N.destroy_params(p);
    if (!NGX_OK(r) || !hnd) {
        rt_log("dlssg: Linux NGX CreateFeature(FrameGeneration, %ux%u fmt=%d) failed (%08x)", w, h, (int)fmt, (unsigned)r);
        return NULL;
    }
    rt_log("dlssg: Linux NGX FrameGeneration feature created (%ux%u fmt=%d)", w, h, (int)fmt);
    return hnd;
}

int vk_ngx_dlssg_eval(VkCommandBuffer cb, void *handle, const VkNgxDlssgEval *e) {
    if (!vk_ngx_dlssg_available() || !handle || !e) return 0;
    NgxParam *p = NULL;
    if (!NGX_OK(N.alloc_params(&p)) || !p) return 0;
    NgxResourceVK bb = ngx_img_res(e->backbuffer, e->backbuffer_view, e->color_fmt, e->w, e->h, VK_IMAGE_ASPECT_COLOR_BIT, 0);
    NgxResourceVK dep = ngx_img_res(e->depth, e->depth_view, VK_FORMAT_D32_SFLOAT, e->rw, e->rh, VK_IMAGE_ASPECT_DEPTH_BIT, 0);
    NgxResourceVK mv = ngx_img_res(e->mv, e->mv_view, VK_FORMAT_R16G16_SFLOAT, e->rw, e->rh, VK_IMAGE_ASPECT_COLOR_BIT, 0);
    NgxResourceVK out = ngx_img_res(e->output, e->output_view, e->color_fmt, e->w, e->h, VK_IMAGE_ASPECT_COLOR_BIT, 1);
    NgxResourceVK hl;
    p_setp(p, "DLSSG.Backbuffer", &bb);
    p_setp(p, "DLSSG.Depth", &dep);
    p_setp(p, "DLSSG.MVecs", &mv);
    p_setp(p, "DLSSG.OutputInterpolated", &out);
    if (e->hudless && e->hudless_view) {
        hl = ngx_img_res(e->hudless, e->hudless_view, e->color_fmt, e->w, e->h, VK_IMAGE_ASPECT_COLOR_BIT, 0);
        p_setp(p, "DLSSG.HUDLess", &hl);
        p_setu(p, "DLSSG.HUDLessSubrectWidth", e->w);
        p_setu(p, "DLSSG.HUDLessSubrectHeight", e->h);
    }
    p_setu(p, "DLSSG.MultiFrameCount", 1u);
    p_setu(p, "DLSSG.MultiFrameIndex", 1u);
    p_setf(p, "DLSSG.JitterOffsetX", e->jx);
    p_setf(p, "DLSSG.JitterOffsetY", e->jy);
    p_setf(p, "DLSSG.MvecScaleX", e->rw ? 1.0f / (float)e->rw : 1.0f);
    p_setf(p, "DLSSG.MvecScaleY", e->rh ? 1.0f / (float)e->rh : 1.0f);
    p_setf(p, "DLSSG.CameraPosX", e->pos[0]);
    p_setf(p, "DLSSG.CameraPosY", e->pos[1]);
    p_setf(p, "DLSSG.CameraPosZ", e->pos[2]);
    p_setf(p, "DLSSG.CameraUpX", e->up[0]);
    p_setf(p, "DLSSG.CameraUpY", e->up[1]);
    p_setf(p, "DLSSG.CameraUpZ", e->up[2]);
    p_setf(p, "DLSSG.CameraRightX", e->right[0]);
    p_setf(p, "DLSSG.CameraRightY", e->right[1]);
    p_setf(p, "DLSSG.CameraRightZ", e->right[2]);
    p_setf(p, "DLSSG.CameraFwdX", e->fwd[0]);
    p_setf(p, "DLSSG.CameraFwdY", e->fwd[1]);
    p_setf(p, "DLSSG.CameraFwdZ", e->fwd[2]);
    p_setf(p, "DLSSG.CameraNear", e->near_m);
    p_setf(p, "DLSSG.CameraFar", e->far_m);
    p_setf(p, "DLSSG.CameraFOV", e->fov_y);
    p_setf(p, "DLSSG.CameraAspectRatio", e->rh ? (float)e->rw / (float)e->rh : 16.0f / 9.0f);
    p_setu(p, "DLSSG.ColorBuffersHDR", (unsigned)(e->hdr != 0));
    p_setu(p, "DLSSG.DepthInverted", (unsigned)(e->inverted != 0));
    p_setu(p, "DLSSG.CameraMotionIncluded", 1u);
    p_setu(p, "DLSSG.Reset", (unsigned)(e->reset != 0));
    p_setu(p, "DLSSG.MVecsSubrectWidth", e->rw);
    p_setu(p, "DLSSG.MVecsSubrectHeight", e->rh);
    p_setu(p, "DLSSG.DepthSubrectWidth", e->rw);
    p_setu(p, "DLSSG.DepthSubrectHeight", e->rh);
    p_setu(p, "DLSSG.InputBackbufferSubrectWidth", e->w);
    p_setu(p, "DLSSG.InputBackbufferSubrectHeight", e->h);
    p_setu(p, "DLSSG.OutputInterpolatedSubrectWidth", e->w);
    p_setu(p, "DLSSG.OutputInterpolatedSubrectHeight", e->h);
    NgxResult r = N.evaluate(cb, (const NgxHandle *)handle, p, NULL);
    if (N.destroy_params) N.destroy_params(p);
    return NGX_OK(r);
}

void vk_ngx_dlssg_release(void *handle) {
    if (handle && N.release) N.release((NgxHandle *)handle);
}
#endif
"""
    text = p.read_text(encoding="utf-8")
    if "vk_ngx_dlssg_available" not in text:
        p.write_text(text + ngx_dlssg_impl, encoding="utf-8")


def patch_vk_fg_cpp() -> None:
    p = Path("runtime/vk_fg.cpp")
    replace_once(
        p,
        '#include "vk_fg.h"\n#include "vk_fsr3.h"',
        '#include "vk_fg.h"\n#include "vk_fsr3.h"\nextern "C" { #include "vk_dlaa.h" }',
    )
    replace_once(
        p,
        '        int n = !strcmp(s, "fsr3") ? VK_FG_FSR3 : VK_FG_OFF;\n'
        '        static char said[16];\n'
        '        if (strncmp(said, s, sizeof said - 1)) {\n'
        '            snprintf(said, sizeof said, "%s", s);\n'
        '            if (n == VK_FG_OFF && strcmp(s, "off")) rt_log("fg: frame_gen = %s is not off or fsr3: off", s);',
        '#ifndef _WIN32\n'
        '        int n = !strcmp(s, "fsr3") ? VK_FG_FSR3 : !strcmp(s, "dlssg") ? VK_FG_DLSSG : VK_FG_OFF;\n'
        '#else\n'
        '        int n = !strcmp(s, "fsr3") ? VK_FG_FSR3 : VK_FG_OFF;\n'
        '#endif\n'
        '        static char said[16];\n'
        '        if (strncmp(said, s, sizeof said - 1)) {\n'
        '            snprintf(said, sizeof said, "%s", s);\n'
        '            if (n == VK_FG_OFF && strcmp(s, "off")) rt_log("fg: frame_gen = %s is not off, fsr3 or dlssg: off", s);',
    )
    replace_once(
        p,
        "extern \"C\" int vk_fg_wanted(void) {\n"
        "    if (vk_fg_engine() != VK_FG_FSR3) return 0;",
        "extern \"C\" int vk_fg_wanted(void) {\n"
        "    VkFgEngine eng = vk_fg_engine();\n"
        "    if (eng != VK_FG_FSR3 && eng != VK_FG_DLSSG) return 0;\n"
        "#ifndef _WIN32\n"
        "    if (eng == VK_FG_DLSSG && !vk_ngx_dlssg_available()) return 0;\n"
        "#endif",
    )


def main() -> None:
    patch_rtao_default()
    patch_vk_dlssg_linux_guard()
    patch_vk_fg_h()
    patch_vk_dlaa_h()
    patch_vk_dlaa_c()
    patch_vk_fg_cpp()
    print("Applied Linux NGX DLSS-G + default RTAO/RTGI patches.")


if __name__ == "__main__":
    main()
