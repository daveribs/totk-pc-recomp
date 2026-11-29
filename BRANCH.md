# Branch `uc-dlssg-050`

A personal branch of the TotK PC port, tuned for running with the UltraCam mod. It contains no UltraCam code;
UltraCam is closed source and comes from its own authors (https://www.nxoptimizer.com/).

Base: upstream `1d88522` (the 0.5.0 base UltraCam's recomp build uses). On top of it:

- **DLSS Frame Generation** through NVIDIA Streamline 2 (`frame_gen = dlssg`, `dlssg_frames`, `dlssg_fps`,
  `dlssg_verbose`). The same code as valentderah/totk-pc-recomp#1595, ported to this base. Streamline's DLLs are not
  in the repository; put `sl.interposer.dll`, `sl.common.dll`, `sl.dlss_g.dll`, `sl.reflex.dll`, `sl.pcl.dll` and
  `nvngx_dlssg.dll` next to `totk.exe`.
- Five changes from 0.5.1, cherry-picked from upstream:
  - #1459: UI laid out for screen shapes from 4:3 to 32:9 (ultrawide)
  - #1442: `dlaa_effects_after = 1` runs the upscaler after fog and clouds (no bright ridge outlines)
  - task/sadef: `sync_ahead` on by default
  - task/idle: `host_checkpoint` on by default
  - #1385: `restbl_cache`
- `romfs.c` also serves `nn::fs::MountRom(const char*)`, which a code mod calls.

## Notes for an UltraCam build

- UltraCam's runtime changes are binary only, so this branch alone builds the port without UltraCam.
- With UltraCam loaded, the port's shadow cascade patch set (`cascade`) is turned off by default because the code mod
  owns shadows. Letting it run gives stable cascade distances (`shadow_range`) and keeps wall shadows from jumping
  between cascades as the camera turns.

Tested on Windows 11, RTX 5090, game 1.4.3, 3440x1440 HDR, DLSS Quality, DLSS-G 2x.
