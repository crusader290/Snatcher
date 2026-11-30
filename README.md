# Snatcher Recompiled (Sega CD) — work in progress

A static recompilation of Konami's **Snatcher** for the Sega CD (US release,
serial `T-95035`) into native C, built on the same reusable Sega CD backend as
[SonicCDRecomp](https://github.com/mstan/SonicCDRecomp).

The original Main 68000, Sub 68000 and Z80 programs are translated ahead of
time into guarded C. The runtime models the Sega CD hardware: buses, Word RAM,
CDC/CDD, PCM, stamp graphics, VDP, FM/PSG audio and backup RAM.

> **Status: first playable scene.** segarecomp's Sega CD pipeline builds
> Snatcher from your BIOS and CUE into a generated-native program with an SDL3
> viewer. Driven by an input script, the program boots through the Konami logo,
> the title and OPTIONS, plays the opening cinematic and credits, and reaches
> the first scene: the Junker HQ lobby with its command menu and dialogue. A
> scripted route ([routes/](routes/)) takes Gillian through Junker HQ, collects
> Metal Gear and the blaster, drives to the factory ruins, and works through
> Gibson's murder scene to the bomb in Little John, where it saves. A second
> route loads that save, wins the first shooting scene, escapes as the factory
> blows up, and goes on through Junker HQ (the Detective's Room evidence,
> Napoleon on the videophone, Katrina's file in Jordan) to Gibson's house, where
> it answers Katrina's questions and saves inside. Build passes along both have
> no typed stop. Details are in
> [docs/FINDINGS.md](docs/FINDINGS.md). The game is not playable end to end yet.

## You supply the inputs

Nothing from the game or the BIOS is in this repository, and nothing derived
from them (extracted files, captures, generated C) is ever committed.

| Input | Expected identity |
|---|---|
| Sega CD BIOS | US Model 1 v1.10, 131,072 bytes, SHA-256 `807384678ef259494d943eddb6954dfc7069693d0dde0c424e2028488d88e81a` |
| Snatcher disc | US CUE/BIN: one MODE1/2352 data track and 20 audio tracks |

## Build and play (Windows)

```bat
git clone https://github.com/crusader290/Snatcher.git
cd Snatcher
build.bat "path	o\Snatcher (Sega CD).cue" "path	o\Sega CD BIOS (US v1.10).bin"
play.bat
```

`build.bat` fetches everything it needs:
- Git, Python and MSYS2 through winget, if they are missing.
- The MSYS2 UCRT64 `gcc`, `cmake`, `ninja` and `SDL3` packages.
- The pinned submodules, with the local patches applied.

It then builds the segarecomp CLI and checks the BIOS SHA-256. It fixes a CUE
whose `FILE` line lacks `.bin`, writes a formatted backup RAM, and compiles the
game along [routes/act1-harry.route](routes/act1-harry.route) and then,
booted from the save that route ends with,
[routes/act1-factory.route](routes/act1-factory.route) into `work\game`. That
last step takes about three hours on a cold cache. Run it with no arguments to
stop after the dependencies.

`play.bat` starts the SDL3 viewer. Controls: arrows, Z/X/C for A/B/C, Return
for Start, Esc for the menu. Saves are kept in `work\save\backup-ram.bin`.
Code the build pass never reached still stops the program with a typed stop,
so play coverage grows with the route.

## Crashes, stops and hangs: Snatcher.log

`play.bat` runs the game under [tools/watchdog.py](tools/watchdog.py), and
`build.bat` logs its stages through it. Everything goes to `Snatcher.log` in
the repo folder. The log is ignored by git, and it rotates to `Snatcher.log.1`
at 5 MiB.

| Log level | Meaning |
|---|---|
| `INFO` | Session start (program hash and build time, repo commit, command) and a clean quit |
| `PROG` | The viewer's own output (SDL and controller diagnostics, runtime notes) |
| `STOP` | Exit 10, a typed stop: the game reached code this build did not compile. Logs the stop class, the CPU and PC, and both CPUs' state |
| `CRASH` | A Windows exception (access violation, stack overflow, missing DLL, ...), with the last program output |
| `HANG` | The window stopped responding for 20 s. A minidump is written; after 5 minutes the watchdog ends the process |
| `ERROR` | Any other failure: disc or backup RAM refused, SDL host failure, a build stage, an outside kill |
| `BUILD` | `build.bat` start, finish and failing stage |

Each problem keeps a folder `work\logs\<label>-<kind>-<time>\` with the
viewer's exit report (`report.json`), its full output (`stderr.txt`) and, for
hangs, `hang.dmp`. Set `SNATCHER_RECORD=1` before `play.bat` to also record the
pad input (`input.txt`). A break can then be replayed headlessly with
`program.exe --input-script`. segarecomp ends a recorded session at 4,096
input events, so recording is off by default. When something breaks, the
`Snatcher.log` lines and the incident folder are what to attach.

## Layout

```
external/segagenesisrecomp   pinned engine (mstan, feature/segacd-backend @ a5d5007)
  └─ external/m68k-recomp-core, external/z80-recomp-core  (pinned by the engine)
external/z80-frontend        pinned SmsRecomp Z80 frontend (smsggrecomp @ 224d5bb)
external/segarecomp          pinned segarecomp (marinocg @ 8fa9f66): second, generic Sega CD pipeline
patches/<submodule>/         local fixes, applied to the pinned submodules by tools/apply_patches.py
tools/                       Snatcher-owned tooling (disc reader, routes, captures, BRAM, CUE fix, watchdog)
routes/                      input routes that drive the build pass through the game
build.bat, play.bat          one-step Windows build and launcher
docs/                        program inventory and bring-up findings
work/, build/, Rom/          private, ignored: owned inputs and everything derived
```

## Manual bring-up (engine probe)

Requirements: Git, Python 3.10+, and MSYS2 with the UCRT64 toolchain plus `SDL3`
(mingw64 `cmake`/`ninja` work as build drivers) on Windows. Keep `build/` and `work/` off `C:`; the engine tools refuse
generated data there.

```sh
git clone --recursive https://github.com/crusader290/Snatcher.git
cd Snatcher
git -C external/segagenesisrecomp submodule update --init external/m68k-recomp-core external/z80-recomp-core
python tools/apply_patches.py
```

Inspect and convert your disc. If your CUE's `FILE` line omits the `.bin`
extension, write a corrected copy of the CUE beside the BIN first:

```sh
python tools/disc.py "Rom/Snatcher (Sega CD).cue" --extract work/extract
python external/segagenesisrecomp/tools/segacd/disc_image.py "Rom/Snatcher (Sega CD).cue" work/snatcher.sgcd
```

Build the engine's generator and discovery probe:

```sh
cmake -S external/segagenesisrecomp/tests/segacd -B build/tools -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/tools --target segacd_module_recompiler segacd_bios_floor_probe
```

Run the probe for about 70 seconds of machine time, with an 8 KiB blank
(`0xFF`-filled) backup RAM image:

```sh
SEGACD_PROBE_PC_ROOTS=1 SEGACD_PROBE_BRAM_IMAGE=work/probe/blank-bram.bin \
  build/tools/segacd_bios_floor_probe BIOS.bin 875000000 work/probe/run work/snatcher.sgcd
python tools/ppm2png.py work/probe/run/*.ppm
python tools/locate_files.py work/extract work/probe/run > work/located.json
```

## Roadmap

1. ~~Disc inventory, engine pin, MinGW build, boot unblocked~~
2. Snatcher recipe: BIOS, IP, SP, SUBCODE and the 53 `DATA_*` sub overlays,
   plus Z80 sound driver captures → guarded native catalogs
3. `Snatcher` runtime target (strict native, no interpreter fallback)
4. Playthrough coverage: boot → title → first save/load → chapter transitions
5. Packaging and release notes

## Credits

- **Matthew Stanley ([mstan](https://github.com/mstan))**: the
  [segagenesisrecomp](https://github.com/mstan/segagenesisrecomp) Sega CD
  backend, [m68k-recomp-core](https://github.com/mstan/m68k-recomp-core),
  [z80-recomp-core](https://github.com/mstan/z80-recomp-core),
  [smsggrecomp](https://github.com/mstan/smsggrecomp) and the reference
  integration [SonicCDRecomp](https://github.com/mstan/SonicCDRecomp), which
  this project follows.
- **marinocg**: [segarecomp](https://github.com/marinocg/segarecomp) (MPL-2.0),
  whose generic Sega CD build (extent discovery, file-first AOT) is used as a
  second pipeline and as a cross-check. Its VDP model independently uses the
  same 788/770 master-clock VINT delay this project patched into the engine.
- **ares team / Near and contributors**: Sega CD device algorithms adapted by
  the engine (ISC).
- **ymfm** by Aaron Giles (BSD-3-Clause), **SDL2** (zlib).

## Licensing

The engine, CPU cores and frontend are submodules under their own licenses:
segagenesisrecomp and its cores use PolyForm Noncommercial 1.0.0, and segarecomp
uses MPL-2.0. Each file under `patches/<submodule>` modifies that submodule and
falls under its terms. Snatcher and its assets
belong to Konami; this is an unofficial, noncommercial fan project and grants
no rights to the game, its BIOS or any trademarks.
