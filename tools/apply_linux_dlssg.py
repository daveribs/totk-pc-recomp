#!/usr/bin/env python3
"""Patch totk-pc-recomp for native Linux NGX DLSS-G, default-on RTAO/RTGI, and SMAA."""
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
        "    return 1;\n"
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

    # Allow frame generation to follow the scene even when DLSS (UPSCALER_DLSS / dlaa) is active.
    text = p.read_text(encoding="utf-8")
    text = re.sub(
        r"if\s*\([^\n]*\)\s*\{[^}]*frame generation off while DLSS runs[^}]*\}",
        "/* DLSS + FG allowed */",
        text,
    )
    text = re.sub(
        r"[^\n]*frame generation off while DLSS runs[^\n]*",
        "/* DLSS + FG allowed */",
        text,
    )
    # Match the format string: "dlaa: the scene is %sfollowed for frame generation"
    idx = text.find("followed for frame generation")
    if idx == -1:
        raise RuntimeError("Could not find 'followed for frame generation' in runtime/vk_dlaa.c")
    start = max(0, idx - 1200)
    window = text[start:idx + 200]
    new_window = window
    for pat in [
        r"&&\s*!\(\s*[A-Za-z0-9_.]+\s*&&\s*!\s*D\.fsr\s*\)",
        r"&&\s*!\(\s*D\.on\s*&&\s*!\s*D\.fsr\s*\)",
        r"&&\s*!\(\s*[A-Za-z0-9_.]+\s*&&\s*[A-Za-z0-9_.]+\s*==\s*UPSCALER_DLSS\s*\)",
        r"&&\s*[A-Za-z0-9_.]+\s*!=\s*UPSCALER_DLSS",
        r"&&\s*!dl_active\(\)",
        r"&&\s*!D\.on\b",
        r"&&\s*!on\b",
        r"if\s*\(\s*D\.on\s*&&\s*!D\.fsr\s*\)\s*fg\s*=\s*0\s*;",
        r"if\s*\(\s*on\s*&&\s*!D\.fsr\s*\)\s*fg\s*=\s*0\s*;",
        r"if\s*\(\s*D\.on\s*\)\s*fg\s*=\s*0\s*;",
        r"if\s*\(\s*on\s*\)\s*fg\s*=\s*0\s*;",
    ]:
        new_window = re.sub(pat, "", new_window)
    if new_window == window:
        raise RuntimeError(f"Did not match FG-with-DLSS guard near 'followed for frame generation':\n{window}")
    text = text[:start] + new_window + text[idx + 200:]
    p.write_text(text, encoding="utf-8")

    ngx_dlssg_impl = """
#ifndef _WIN32
int vk_ngx_dlssg_available(void) { return N.loaded && N.fg_available; }

static VkImageView ngx_make_view(VkDevice dev, VkImage img, VkFormat fmt, VkImageAspectFlags aspect) {
    if (!img) return VK_NULL_HANDLE;
    VkImageViewCreateInfo ci = {VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
    ci.image = img;
    ci.viewType = VK_IMAGE_VIEW_TYPE_2D;
    ci.format = fmt;
    ci.subresourceRange = (VkImageSubresourceRange){aspect, 0, 1, 0, 1};
    VkImageView v = VK_NULL_HANDLE;
    vkCreateImageView(dev, &ci, NULL, &v);
    return v;
}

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

typedef struct {
    VkImage img;
    VkFormat fmt;
    VkImageAspectFlags aspect;
    VkImageView view;
} NgxViewCache;
static NgxViewCache g_dlssg_views[16];

static VkImageView ngx_cached_view(VkDevice dev, VkImage img, VkFormat fmt, VkImageAspectFlags aspect) {
    if (!img) return VK_NULL_HANDLE;
    for (int i = 0; i < 16; i++) {
        if (g_dlssg_views[i].img == img && g_dlssg_views[i].fmt == fmt && g_dlssg_views[i].aspect == aspect)
            return g_dlssg_views[i].view;
    }
    static int next_slot = 0;
    int s = next_slot++ & 15;
    if (g_dlssg_views[s].view) vkDestroyImageView(dev, g_dlssg_views[s].view, NULL);
    g_dlssg_views[s] = (NgxViewCache){img, fmt, aspect, ngx_make_view(dev, img, fmt, aspect)};
    return g_dlssg_views[s].view;
}

int vk_ngx_dlssg_eval(VkCommandBuffer cb, void *handle, const VkNgxDlssgEval *e) {
    if (!vk_ngx_dlssg_available() || !handle || !e) return 0;
    VkCtx *c = vk_ctx();
    if (!c || !c->device) return 0;
    NgxParam *p = NULL;
    if (!NGX_OK(N.alloc_params(&p)) || !p) return 0;
    VkImageView bb_v = ngx_cached_view(c->device, e->backbuffer, e->color_fmt, VK_IMAGE_ASPECT_COLOR_BIT);
    VkImageView dep_v = ngx_cached_view(c->device, e->depth, VK_FORMAT_D32_SFLOAT, VK_IMAGE_ASPECT_DEPTH_BIT);
    VkImageView mv_v = ngx_cached_view(c->device, e->mv, VK_FORMAT_R16G16_SFLOAT, VK_IMAGE_ASPECT_COLOR_BIT);
    VkImageView out_v = ngx_cached_view(c->device, e->output, e->color_fmt, VK_IMAGE_ASPECT_COLOR_BIT);
    NgxResourceVK bb = ngx_img_res(e->backbuffer, bb_v, e->color_fmt, e->w, e->h, VK_IMAGE_ASPECT_COLOR_BIT, 0);
    NgxResourceVK dep = ngx_img_res(e->depth, dep_v, VK_FORMAT_D32_SFLOAT, e->rw, e->rh, VK_IMAGE_ASPECT_DEPTH_BIT, 0);
    NgxResourceVK mv = ngx_img_res(e->mv, mv_v, VK_FORMAT_R16G16_SFLOAT, e->rw, e->rh, VK_IMAGE_ASPECT_COLOR_BIT, 0);
    NgxResourceVK out = ngx_img_res(e->output, out_v, e->color_fmt, e->w, e->h, VK_IMAGE_ASPECT_COLOR_BIT, 1);
    NgxResourceVK hl;
    p_setp(p, "DLSSG.Backbuffer", &bb);
    p_setp(p, "DLSSG.Depth", &dep);
    p_setp(p, "DLSSG.MVecs", &mv);
    p_setp(p, "DLSSG.OutputInterpolated", &out);
    if (e->hudless) {
        VkImageView hl_v = ngx_cached_view(c->device, e->hudless, e->color_fmt, VK_IMAGE_ASPECT_COLOR_BIT);
        hl = ngx_img_res(e->hudless, hl_v, e->color_fmt, e->w, e->h, VK_IMAGE_ASPECT_COLOR_BIT, 0);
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
    static int logged_fail = 0;
    if (!NGX_OK(r) && !logged_fail) {
        logged_fail = 1;
        rt_log("dlssg: Linux NGX EvaluateFeature(FrameGeneration) failed (%08x)", (unsigned)r);
    }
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
        '#include "vk_fg.h"\n#include "vk_fsr3.h"\nextern "C" {\n#include "vk_dlaa.h"\n}',
    )
    replace_once(
        p,
        "    uint64_t drain_run, sdk_run, prep_ns, prep_run;   // prep: the prepare's share of sdk\n} g;",
        "    uint64_t drain_run, sdk_run, prep_ns, prep_run;   // prep: the prepare's share of sdk\n"
        "#ifndef _WIN32\n"
        "    void *ngx_dlssg;\n"
        "    uint32_t ngx_w, ngx_h;\n"
        "    VkFormat ngx_fmt;\n"
        "    VkFgScene last_scene;\n"
        "#endif\n"
        "} g;",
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
        'extern "C" void vk_fg_init(void) {\n'
        '    if (vk_fg_engine() == VK_FG_FSR3) start();\n'
        '}',
        'extern "C" void vk_fg_init(void) {\n'
        '    VkFgEngine eng = vk_fg_engine();\n'
        '    if (eng == VK_FG_FSR3 || eng == VK_FG_DLSSG) start();\n'
        '}',
    )
    replace_once(
        p,
        'extern "C" int vk_fg_wanted(void) {\n'
        '    if (vk_fg_engine() != VK_FG_FSR3) return 0;',
        'extern "C" int vk_fg_wanted(void) {\n'
        '    VkFgEngine eng = vk_fg_engine();\n'
        '    if (eng != VK_FG_FSR3 && eng != VK_FG_DLSSG) return 0;\n'
        '#ifndef _WIN32\n'
        '    if (eng == VK_FG_DLSSG && !vk_ngx_dlssg_available()) return 0;\n'
        '#endif',
    )
    text = p.read_text(encoding="utf-8")
    text = text.replace(
        'extern "C" int vk_fg_prepare(VkCommandBuffer cb, const VkFgScene *s) {',
        'extern "C" int vk_fg_prepare(VkCommandBuffer cb, const VkFgScene *s) {\n'
        '#ifndef _WIN32\n'
        '    if (s) g.last_scene = *s;\n'
        '#endif',
        1,
    )
    m = re.search(r"ffxFrameInterpolationDispatch\s*\(", text)
    if m:
        hook = (
            '#ifndef _WIN32\n'
            '    if (vk_fg_engine() == VK_FG_DLSSG && vk_ngx_dlssg_available()) {\n'
            '        if (!g.ngx_dlssg || g.ngx_w != w || g.ngx_h != h || g.ngx_fmt != g.ofmt) {\n'
            '            if (g.ngx_dlssg) vk_ngx_dlssg_release(g.ngx_dlssg);\n'
            '            g.ngx_dlssg = vk_ngx_dlssg_create(cb, w, h, g.ofmt);\n'
            '            g.ngx_w = w; g.ngx_h = h; g.ngx_fmt = g.ofmt;\n'
            '        }\n'
            '        if (g.ngx_dlssg) {\n'
            '            VkNgxDlssgEval ev = {};\n'
            '            ev.backbuffer = win;\n'
            '            ev.depth = g.last_scene.depth;\n'
            '            ev.mv = g.last_scene.mv;\n'
            '            ev.hudless = g.hl[g.k].img;\n'
            '            ev.output = g.out[g.k].img;\n'
            '            ev.color_fmt = g.ofmt;\n'
            '            ev.w = w; ev.h = h;\n'
            '            ev.rw = g.last_scene.w; ev.rh = g.last_scene.h;\n'
            '            ev.jx = g.last_scene.jx; ev.jy = g.last_scene.jy;\n'
            '            ev.near_m = g.last_scene.near_m; ev.far_m = g.last_scene.far_m; ev.fov_y = g.last_scene.fov_y;\n'
            '            memcpy(ev.pos, g.last_scene.pos, sizeof ev.pos);\n'
            '            memcpy(ev.up, g.last_scene.up, sizeof ev.up);\n'
            '            memcpy(ev.right, g.last_scene.right, sizeof ev.right);\n'
            '            memcpy(ev.fwd, g.last_scene.fwd, sizeof ev.fwd);\n'
            '            ev.inverted = g.last_scene.inverted;\n'
            '            ev.reset = g.reset;\n'
            '            ev.hdr = g.hl_hdr;\n'
            '            if (vk_ngx_dlssg_eval(cb, g.ngx_dlssg, &ev)) {\n'
            '                full_barrier(cb);\n'
            '                g.gen_ok = true;\n'
            '                g.gen_win = win;\n'
            '                g.gens++;\n'
            '                return 1;\n'
            '            }\n'
            '        }\n'
            '    }\n'
            '#endif\n'
        )
        line_start = text.rfind("\n", 0, m.start()) + 1
        text = text[:line_start] + hook + text[line_start:]
    p.write_text(text, encoding="utf-8")


def patch_menu_scene_upscaler() -> None:
    """Show DLSS in the Scene Upscaler menu on Linux if and only if vk_dlaa_available()."""
    p = Path("runtime/ui/menu.cpp")
    text = p.read_text(encoding="utf-8")
    if "vk_dlaa_available" not in text:
        text = text.replace(
            'int vk_ao_needs_restart(void);',
            'int vk_ao_needs_restart(void);\nint vk_dlaa_available(void);',
            1,
        )
    idx = text.find("TOTK_SCENE_UPSCALER")
    if idx != -1:
        start = max(0, idx - 1500)
        window = text[start:idx + 200]
        new_window = re.sub(
            r"#ifdef\s+_WIN32\s*\n([^#]*?\"dlss\"[^#]*?)\n#endif",
            r"#ifdef _WIN32\n\1\n#else\n    if (vk_dlaa_available()) {\n\1\n    }\n#endif",
            window,
            flags=re.DOTALL,
        )
        if new_window == window:
            new_window = re.sub(r"vk_dlaa_wanted\(\)", "vk_dlaa_available()", window)
        text = text[:start] + new_window + text[idx + 200:]
    p.write_text(text, encoding="utf-8")


def patch_smaa() -> None:
    """Add SMAA (off|low|medium|high|ultra) to cfg.c, color_grade.comp, vk_color.c, and menu.cpp."""
    cfg = Path("runtime/cfg.c")
    replace_once(cfg, '    "SKIP_CS",\n    "SPEED_PROBE",', '    "SKIP_CS",\n    "SMAA",\n    "SPEED_PROBE",')
    replace_once(cfg, '    {"FXAA", "display"},', '    {"FXAA", "display"},\n    {"SMAA", "display"},')
    replace_once(
        cfg,
        '    {"FXAA", "1", "0|1", LIVE},',
        '    {"FXAA", "1", "0|1", LIVE},\n    {"SMAA", "off", "off|low|medium|high|ultra", LIVE},',
    )

    Path("runtime/shaders/color_grade.comp").write_text(
        """#version 450
layout(local_size_x = 8, local_size_y = 8) in;
layout(binding = 0) uniform sampler2D src;
layout(binding = 1, rgba16f) uniform writeonly image2D dst;
layout(push_constant) uniform P {
    ivec2 offset;
    ivec2 size;
    vec4 adj;
    int smaa_level;
} pc;

float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

vec3 fetch_clamped(ivec2 p) {
    ivec2 q = clamp(p, ivec2(0), pc.size - 1);
    return texelFetch(src, q + pc.offset, 0).rgb;
}

vec3 apply_smaa(ivec2 p, vec3 c, int level) {
    float thresh = (level == 1) ? 0.15 : (level == 2) ? 0.10 : (level == 3) ? 0.05 : 0.025;
    int max_steps = (level == 1) ? 4 : (level == 2) ? 8 : (level == 3) ? 16 : 32;

    float lC = luma(c);
    vec3 cL = fetch_clamped(p + ivec2(-1, 0));
    vec3 cR = fetch_clamped(p + ivec2( 1, 0));
    vec3 cU = fetch_clamped(p + ivec2( 0,-1));
    vec3 cD = fetch_clamped(p + ivec2( 0, 1));

    float dL = abs(lC - luma(cL));
    float dR = abs(lC - luma(cR));
    float dU = abs(lC - luma(cU));
    float dD = abs(lC - luma(cD));

    float maxH = max(dU, dD);
    float maxV = max(dL, dR);
    if (max(maxH, maxV) < thresh) return c;

    bool horiz = maxH >= maxV;
    ivec2 stepDir = horiz ? ivec2(1, 0) : ivec2(0, 1);
    ivec2 perpDir = horiz ? ((dU >= dD) ? ivec2(0, -1) : ivec2(0, 1))
                          : ((dL >= dR) ? ivec2(-1, 0) : ivec2(1, 0));
    vec3 blendCol = horiz ? ((dU >= dD) ? cU : cD) : ((dL >= dR) ? cL : cR);

    int distNeg = 0, distPos = 0;
    for (int i = 1; i <= max_steps; i++) {
        ivec2 q = p - stepDir * i;
        float diff = abs(luma(fetch_clamped(q)) - luma(fetch_clamped(q + perpDir)));
        if (diff < thresh * 0.5) break;
        distNeg = i;
    }
    for (int i = 1; i <= max_steps; i++) {
        ivec2 q = p + stepDir * i;
        float diff = abs(luma(fetch_clamped(q)) - luma(fetch_clamped(q + perpDir)));
        if (diff < thresh * 0.5) break;
        distPos = i;
    }

    float edgeLen = float(distNeg + distPos + 1);
    float pos = float(min(distNeg, distPos));
    float w = clamp((0.5 - pos / (edgeLen + 1.0)) * 0.75, 0.0, 0.5);
    return mix(c, blendCol, w);
}

void main() {
    ivec2 p = ivec2(gl_GlobalInvocationID.xy);
    if (any(greaterThanEqual(p, pc.size))) return;
    vec3 c = texelFetch(src, p + pc.offset, 0).rgb;
    if (pc.smaa_level > 0) c = apply_smaa(p, c, pc.smaa_level);
    c += pc.adj.x;
    c = (c - 0.5) * pc.adj.y + 0.5;
    c = mix(vec3(dot(c, vec3(0.2126, 0.7152, 0.0722))), c, pc.adj.z);
    c = pow(max(c, vec3(0.0)), vec3(pc.adj.w));
    imageStore(dst, p, vec4(clamp(c, 0.0, 1.0), 1.0));
}
""",
        encoding="utf-8",
    )

    vc = Path("runtime/vk_color.c")
    replace_once(
        vc,
        "    float adj[4];                  // brightness (added), contrast, saturation, gamma\n} C = {.seen = ~0u};",
        "    float adj[4];                  // brightness (added), contrast, saturation, gamma\n    int smaa;\n} C = {.seen = ~0u};",
    )
    replace_once(
        vc,
        "    VkPushConstantRange pr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, 32};",
        "    VkPushConstantRange pr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, 36};",
    )
    replace_once(
        vc,
        '        C.adj[3] = (float)cfg_double("TOTK_COLOR_GAMMA");\n'
        '    }\n'
        '    return C.adj[0] != 0.0f || C.adj[1] != 1.0f || C.adj[2] != 1.0f || C.adj[3] != 1.0f;',
        '        C.adj[3] = (float)cfg_double("TOTK_COLOR_GAMMA");\n'
        '        const char *sm = cfg_value("TOTK_SMAA");\n'
        '        C.smaa = !strcmp(sm, "low") ? 1 : !strcmp(sm, "medium") ? 2 : !strcmp(sm, "high") ? 3 : !strcmp(sm, "ultra") ? 4 : 0;\n'
        '    }\n'
        '    return C.smaa > 0 || C.adj[0] != 0.0f || C.adj[1] != 1.0f || C.adj[2] != 1.0f || C.adj[3] != 1.0f;',
    )
    replace_once(
        vc,
        '    struct { int32_t offset[2], size[2]; float adj[4]; } pc = {{crop[0], crop[1]}, {crop[2], crop[3]},\n'
        '                                                              {C.adj[0], C.adj[1], C.adj[2], C.adj[3]}};',
        '    struct { int32_t offset[2], size[2]; float adj[4]; int32_t smaa; } pc = {\n'
        '        {crop[0], crop[1]}, {crop[2], crop[3]}, {C.adj[0], C.adj[1], C.adj[2], C.adj[3]}, C.smaa};',
    )

    mp = Path("runtime/ui/menu.cpp")
    text = mp.read_text(encoding="utf-8")
    if '"TOTK_SMAA"' not in text:
        m = re.search(r'[^\n]*"TOTK_FXAA"[^\n]*\n', text)
        if m:
            smaa_row = (
                '    {\n'
                '        static const char *const kSmaaV[] = {"off", "low", "medium", "high", "ultra"};\n'
                '        static const char *const kSmaaN[] = {"Off", "Low", "Medium", "High", "Ultra"};\n'
                '        const char *cur_v = cfg_value("TOTK_SMAA");\n'
                '        int cur_i = 0;\n'
                '        for (int i = 0; i < 5; i++) if (!strcmp(cur_v, kSmaaV[i])) cur_i = i;\n'
                '        int act = opt_text_row("TOTK_SMAA", "SMAA", kSmaaN[cur_i], cur_i == 0 ? "default" : nullptr,\n'
                '                               "Subpixel Morphological Anti-Aliasing (Off / Low / Medium / High / Ultra).", false);\n'
                '        if (act == 2 || act == 1) { cfg_set("TOTK_SMAA", kSmaaV[(cur_i + 1) % 5]); opt_save_soon(); }\n'
                '        else if (act == -1) { cfg_set("TOTK_SMAA", kSmaaV[(cur_i + 4) % 5]); opt_save_soon(); }\n'
                '    }\n'
            )
            text = text[:m.end()] + smaa_row + text[m.end():]
            mp.write_text(text, encoding="utf-8")


def main() -> None:
    patch_rtao_default()
    patch_vk_dlssg_linux_guard()
    patch_vk_fg_h()
    patch_vk_dlaa_h()
    patch_vk_dlaa_c()
    patch_vk_fg_cpp()
    patch_menu_scene_upscaler()
    patch_smaa()
    print("Applied Linux NGX DLSS-G + DLSS+FG scene follow + supported-only DLSS menu + SMAA + default RTAO/RTGI patches.")


if __name__ == "__main__":
    main()
