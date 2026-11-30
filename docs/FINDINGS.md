# Bring-up findings

## 1. Boot hang: VINT asserted at the same instant as the VBLANK flag

**Symptom.** With the qualified v1.10 BIOS, the probe showed the BIOS screens
and the disc's licence screen, then a black screen forever. Only about 226
sectors were read in 70 s of machine time and no CDDA played.

**Diagnosis**, from the probe trace (`SEGACD_PROBE_TRACE_MODE=1`):

- The Main vertical-interrupt handler (IP, entry `FF06C8`) runs the game's frame
  logic, guarded by a busy byte at `FFE028`. While that logic is in progress,
  each later VINT only bumps a comm counter, raises Sub INT2 and returns.
- The interrupted frame logic polls `btst #3,$C00005` / `beq` at `FF2D34`,
  waiting for the VDP VBLANK status bit.
- The engine set the VBLANK flag and raised IRQ6 at the same host event.
  The nested handler is taken before the next poll and outlasts the blanking
  period, so the poll never observes bit 3 set.
- The frame logic therefore never completes and Main never re-requests
  Word RAM (DMNA). The Sub CPU, inside its INT2 handler at `D648` with SR mask
  level 2, waits forever for DMNA.

**Fix**
([patches/segagenesisrecomp/0001](../patches/segagenesisrecomp/0001-delay-vint-after-vblank-flag.patch)).
The VDP raises VBLANK at the start of line 224 and asserts the level-6
interrupt 788 master clocks later, about 112 main-CPU cycles. This window is
what lets original polling loops see the flag. The Z80 interrupt keeps its
previous timing. The same model is in the diagnostic probe (patch 0002).

**Result.** The probe proceeds through the intro: 1,823 sectors read and 719
CDDA sectors played in the same window. No game-specific code was added.

The fix uses 788 master clocks in H40 and 770 in H32, selected from VDP
register 12. segarecomp's VDP model (`SCD_VINT_H40_MCLK` / `SCD_VINT_H32_MCLK`)
uses the same values independently.

## 2. Program inventory

See [PROGRAM_INVENTORY.md](PROGRAM_INVENTORY.md).

## 3. segarecomp self-service build of Snatcher

[segarecomp](https://github.com/marinocg/segarecomp) (`external/segarecomp`)
builds with MSYS2 MinGW after
[patch 0001](../patches/segarecomp/0001-mingw-gnu-ld-stack-reservation.patch):
GNU ld spells the 8 MiB stack reservation `--stack`, not `/STACK:`.

| Build | Stop | What it showed |
|---|---|---|
| no backup RAM | `backup_ram_unsupported` (sub) | segarecomp requires a backup RAM image; any access without one is a typed stop |
| `--backup-ram` blank (`0xFF`) | `cdc_destination_unsupported` (sub `$7598`, destination 5) | the boot `SP` loads `SUBCODE.BIN` to PRG RAM `$D400` by CDC DMA, which segarecomp did not implement |
| + [patch 0002](../patches/segarecomp/0002-cdc-dma-to-prg-and-pcm-ram.patch) (CDC DMA to PRG and PCM RAM) | `entry_not_compiled` (main `$FFE100` → `$FFE290`) | `SUBCODE` is now admitted from the disc (sub `$CC00`–`$1A3FF`) and runs native |
| + SP-tail extent, developer driver (no main Z80) | `main_device_unsupported` (main `$FF5832` reads `$A04000`) | 27 M instructions; Snatcher's main CPU reads the YM2612 status port directly, which needs segarecomp's attached Z80 and FM devices |
| + self-service build, main Z80 + YM2612/PSG, SDL3 viewer | `entry_not_compiled` (sub `$E16E` → `$285CE`) | 56.7 M instructions and a playable `program-viewer`; the next frontier is the `DATA_*` overlays at `$28000` |

Patch 0002 gives destinations 5 (PRG RAM, register × 8, honours write protect,
notes overlay writes) and 4 (PCM wave bank, register × 4, low byte at even
address) writers on segarecomp's existing DMA timing and transfer-end
interrupt. The address semantics match the engine's ares-derived `dma.c`.

The main-CPU stop is code copied from the tail of the system-area `SP`, disc
user-data offsets `$7B00`–`$7FFF`, into main RAM `$FFE100`–`$FFE5FF` through
Word RAM (`$37800`). Extent discovery does not trace that indirect path, so the
span is admitted explicitly with `--disc-image main:31488:16769280:1280`.

### Toolchain notes

- Build segarecomp and the generated programs with MSYS2 **UCRT64**
  (`C:/msys64/ucrt64/bin/gcc.exe`). The mingw64 (msvcrt) C runtime lacks
  C11 `timespec_get`, which the viewer uses. Do not mix a mingw64-built
  segarecomp CLI with UCRT64 DLLs on PATH; it fails to start (exit 127).
- SDL3 for the viewer: `pacman -S mingw-w64-ucrt-x86_64-sdl3`, then
  `--viewer 1 --sdl3-include C:/msys64/ucrt64/include --sdl3-lib C:/msys64/ucrt64/lib`.
- GCC links need `--link-arg -Wl,--stack,8388608`
  ([patch 0003](../patches/segarecomp/0003-mingw-gcc-program-builds.patch)
  limits the MSVC-only `#pragma comment` to MSVC/clang and adds the flag to
  the developer driver).
- Admit the SP-tail main code with
  `--emit-arg --disc-image --emit-arg main:31488:16769280:1280`.

Current command (`work/` holds owned inputs and outputs, never committed):

```sh
segarecomp sega-cd build --cue "Rom/Snatcher (Sega CD).fixed.cue" --bios <bios> \
  --output work/scd-build --runtime-dir external/segarecomp \
  --cc C:/msys64/ucrt64/bin/gcc.exe --cxx C:/msys64/ucrt64/bin/g++.exe \
  --cache-dir work/scd-cache-ucrt --jobs 8 --backup-ram work/probe/blank-bram.bin \
  --budget 400000000 --link-arg -Wl,--stack,8388608 \
  --emit-arg --disc-image --emit-arg main:31488:16769280:1280 \
  --viewer 1 --sdl3-include C:/msys64/ucrt64/include --sdl3-lib C:/msys64/ucrt64/lib
```

## 4. A formatted backup RAM image, made by the BIOS

With the `0xFF` image, the file-first build runs its whole 400 M-instruction
budget with no typed stop: the Konami logo renders natively at about 30 s.
At about 60 s Snatcher shows its "initialise the memory first" screen, because
the internal backup RAM is unformatted. segarecomp expects a *formatted* empty
image, so the BIOS formats one in the diagnostic probe (no disc mounted, from
the blank image). The pad script drives the v1.10 control panel:
panel → Down → Right (OPTION) → C → any button → Up (FORMAT, built-in) → C →
Left (YES) → C.

```sh
SEGACD_PROBE_BRAM_IMAGE=work/probe/blank-bram.bin SEGACD_PROBE_PAD_EVENTS_OVERRIDE_START=1 \
SEGACD_PROBE_PAD_EVENTS="1400:2:0x20,1500:2:0x2,1540:2:0x8,1580:2:0x20,1700:2:0x20,1800:2:0x1,1840:2:0x20,1900:2:0x4,1940:2:0x20" \
  build/tools/segacd_bios_floor_probe <bios> 460000000 work/probe/bram-format
cp work/probe/bram-format/backup-ram.bin work/probe/formatted-bram.bin
```

Only the 64-byte directory header at the end of RAM changes; it ends in
`SEGA_CD_ROM` … `RAM_CARTRIDGE___`. Pass the result as `--backup-ram`. Like
every BIOS-derived file, it stays in ignored local storage.

`tools/canon2png.py` converts segarecomp's `--capture-dir` frames
(`canon_<onset>.bin`) to PNG for checking.

## 5. Title screen, input scripts and the one-word Word RAM DMA

With the BIOS-formatted backup RAM, the file-first build boots natively through
the Konami logo to Snatcher's title screen (NEW GAME menu, about 50 s) and
waits there for input.

`tools/make_input_script.py` writes segarecomp input scripts from frame-based
presses. One NTSC frame is 262 × 3420 master clocks × 500,000 ticks. Example:
`make_input_script.py work/input-title.txt 3100:8:START every:3300:12000:90:6:A`
presses Start on the title, then taps A every 90 frames.

Pressing Start stopped the game with `vdp_dma_unsupported` (main `$FF1AB6`): a
VDP DMA of length 1 from 2M Word RAM `$23A002`, owned by main. The Word RAM
source arrives one bus cycle late, so a one-word transfer leaves only the stale
bus word, which is not written. The destination advances by the
auto-increment and the transfer ends.
[Patch 0004](../patches/segarecomp/0004-vdp-dma-single-word-from-word-ram.patch)
models exactly that, in the 2M and 1M branches. It sets the length counter to 0,
moves the source one word, rewrites the command address and clears the
command's DMA bit, so the VDP only latches the address. Subtracting one would
be wrong: a length of 0 means 65,536 words on this VDP.

### Getting from the title into a new game

On the title (about frame 3000) neither A nor C starts a game, and Start
opens OPTIONS. Inside OPTIONS, Down moves the cursor. GUN ADJUST is skipped
with "joypad only", so QUIT is three Downs away, and C on QUIT starts a new
game; the opening disclaimer appears at about frame 4300. The pad model is
fine: Start and A, and C and the directions, each work in their own read phase.

```sh
python tools/make_input_script.py work/input-story.txt \
  3400:3:START 3600:3:DOWN 3640:3:DOWN 3680:3:DOWN 3800:3:C every:4400:60000:90:6:C
```

The trailing C taps advance the opening text so a build pass covers the first
chapter's code.

### Word RAM DMA ending exactly at the window edge

Following that route, the build ran 870 M instructions and bound three
`DATA_*` scene overlays at `$28000` before the same DMA routine
(`$FF1AB6`) stopped. It was a 16-word transfer from `$23FFE2` in 2M mode,
owned by main. segarecomp bounded the range by the full length
(`$240002`), but with the one-cycle source delay the last source word is
never fetched, so the transfer reads only `$23FFE2`–`$23FFFF`.
[Patch 0005](../patches/segarecomp/0005-vdp-dma-word-ram-bound-on-read-words.patch)
bounds the 2M branch by the words actually read. A transfer that truly
crosses the window still stops.

## 6. Through the intro to the first scene

segarecomp refuses an input script over 64 KiB or 4,096 events as
`input_refused too_large` before the first pass; `make_input_script.py` now
checks both limits when it writes. C taps every 120 frames fit:

```sh
python tools/make_input_script.py work/input-story-long.txt   3400:3:START 3600:3:DOWN 3640:3:DOWN 3680:3:DOWN 3800:3:C every:4400:110000:120:6:C
```

With patches 0001 to 0005, the self-service build with `--budget 10000000000`
finishes in six rounds with `budget_exhausted` and no typed stop. File-first
admission binds 87 images (18,362 entry offsets). Replaying the program with
`--capture-onset` (at most eight onsets per run) shows the following:

| Frame | Screen |
|---|---|
| 20,000 | Opening credits over the city |
| 35,000 | Junker HQ lobby: Mika's dialogue in the text window |
| 50,000 to 130,000 | Junker HQ lobby, command menu (ENTER, LOOK, INVESTIGATE, TALK) |

The repeated C taps keep choosing ENTER, which Mika refuses, so the scene
loops. Going further needs a script that moves through the command menu.

## 7. A scripted route through the Junker HQ lobby

The game advances text only on C (A and B do nothing), and C on a menu
reselects the highlighted item. So a blind stream of C taps loops on whatever
the cursor is on. In the lobby that is ENTER, which Mika refuses forever. A
route therefore needs the exact number of text pages for each action.

- `tools/route.py` compiles a route file into an input script. Its steps are
  `nav` (cursor moves), `sel` (C on the item), `text N` (one C per page) and
  `measure N`. `measure N` also prints a capture onset just before each tap.
- A probe replays the built program with `--until-tick` and those onsets. It
  reaches the lobby in about 3 minutes, so several probes run in parallel.
- `tools/canon_sheet.py` tiles the captures into one PNG. The capture just
  before each tap shows whether the game still waits on text or is back at
  the menu.

Menu behaviour that matters for routing:
- The top-level cursor keeps its index, and items can be inserted above it.
- A submenu's cursor starts at the top again.
- The cursor wraps at both ends.

The lobby route
([routes/act1-chief.route](../routes/act1-chief.route)) follows the order
in the [LP Archive walkthrough](https://lparchive.org/Snatcher-(Screenshot)/Update%202/):

| Step | Pages |
|---|---|
| Lobby ENTER (Mika asks for ID; TALK appears) | timed taps |
| Lobby TALK (close-up; menu ready at about frame 35,400) | none |
| ASK about Mika, first time | 4 |
| ASK about Mika, second time | 2 |
| ASK about Junkers (adds ENTER at the top of the close-up menu) | 3 |
| ENTER (Mika opens the doors, then shows the tour menu) | the 6th tap picks CHIEF'S OFFICE |

At about frame 42,000 the Chief's office is on screen. Its menu is EXIT, LOOK,
INVESTIGATE, ASK. With the cursor on EXIT, steady taps make Mika repeat that
the Chief has not finished, so the next stretch needs ASK.

A self-service build along this route (`--budget 10000000000`, input script
from `route.py routes/act1-chief.route`) finished in six rounds (59 minutes)
with `budget_exhausted` and no typed stop. The lobby close-up, the tour and
the Chief's office need no images beyond the 87 that file-first admission
already binds.

### The Chief's office and the Junker ID

[routes/act1-engineering.route](../routes/act1-engineering.route) continues
the lobby route.

| Step | Pages |
|---|---|
| The Chief's voiced briefing (portraits, no text) | 10 timed taps; then his menu: EXIT, LOOK, INVESTIGATE, ASK |
| ASK about Junkers | 2 |
| ASK about Junker authority | 7 |
| ASK about Junker duties | 2 |
| ASK about Junker staff | 2 |
| ASK about Snatchers (all five asked: the voiced ID card scene) | 3 + 10 taps; POSSESSIONS and ABOUT NAVIGATORS appear |
| ASK about Navigators | 1 |
| EXIT, then Mika's tour menu: ENGINEERING ROOM | 1 page each |
| Engineering Room: Harry is out | 2; menu EXIT, LOOK, ASK, POSSESSIONS |

A menu can be drawn before it accepts input while a voice line is still
playing. After the ID scene, cursor moves are dropped for about 300 frames,
so the route waits 400 frames there. Asking a topic again opens an ASK AGAIN
/ ABOUT OTHER prompt and repeats the answer, so the route asks each topic
once.

### Engineering Room and Detective's Room

[routes/act1-detective.route](../routes/act1-detective.route) continues from
the Engineering Room. In each room the top-level cursor stays on ASK, and the
topic list starts at the top again.

| Step | Pages |
|---|---|
| ASK about Harry, four times (a new answer each time; later asks repeat) | 1 each |
| ASK about Navigators | 1 |
| ASK about Gibson (adds ABOUT KATRINA) | 2 |
| ASK about Katrina | 1; no event follows |
| EXIT, then the tour menu: DETECTIVE'S ROOM | 1 page each |
| Detective's Room tour | 3; menu EXIT, LOOK, ASK, POSSESSIONS |

A build pass driven along this route (with C taps continuing to frame 100000)
ran clean: 6 rounds, ending only when the instruction budget ran out
(`budget_exhausted`, no typed stop). Rounds 1 to 4 picked up new code in the
Engineering Room and Detective's Room scenes (`entry_not_compiled`, then
`code_bytes_mismatch` as overlays loaded), and round 5 needed no more.

### Junker HQ to the factory ruins

[routes/act1-harry.route](../routes/act1-harry.route) carries on from the
Detective's Room to the second room inside the factory ruins, about frame
109900. Probing used the same replay-and-capture method. Two new habits of the
game:

- **Cutscenes with no text box.** Harry fetching Metal Gear, the blaster, the
  turbocycle drive and the scream at the factory show portraits or animation
  with no text window. The captures can't show whether C taps during them do
  anything, so the route keeps the probed tap timing exactly. A new `tap N`
  step (taps without the trailing wait) makes that possible: each new section
  of the route compiles to an exact prefix of the probe input that found it.
- **A menu pick can be a story gate.** Harry is only back once the Computer
  Room and Shooting Range have been visited, and the factory door only opens
  after every LOOK and INVESTIGATE item and a second videophone call. A
  second call alone gives a short 1-page answer and opens nothing.

| Step | Pages |
|---|---|
| Detective's Room LOOK: MIKA'S FACE, MONITOR, NEAR DESK, FAR DESK, AREA | 2, 2, 2, 1, 1; no event |
| Detective's Room ASK: HARRY, NAVIGATORS, GIBSON, KATRINA | 1 each; no event |
| EXIT, then the tour menu (cursor back on CHIEF'S OFFICE) | 1; CHIEF'S OFFICE, ENGINEERING ROOM, DETECTIVE'S ROOM, COMPUTER ROOM, SHOOTING RANGE |
| ENGINEERING ROOM straight from the Detective's Room | Harry is still out |
| COMPUTER ROOM | 2; menu EXIT, LOOK, ASK, POSSESSIONS |
| SHOOTING RANGE | 1; menu EXIT, LOOK, ASK, PRACTICE, POSSESSIONS |
| SHOOTING RANGE: PRACTICE | 7, then the target screen (Mika lends her raygun) |
| ENGINEERING ROOM after both visits | 2, then Harry's scene (6 taps); menu LOOK, INVESTIGATE, ASK, POSSESSIONS (no EXIT) |
| Harry ASK: ABOUT NAVIGATORS | Metal Gear cutscene (15 taps); the topic becomes ABOUT METAL GEAR |
| ABOUT METAL GEAR | 12 (save, light, videophone) |
| ABOUT BLASTER | blaster cutscene (12 taps) |
| ABOUT SNATCHERS | 6, then an event with no input: a videophone call, then outside by the turbocycle |
| Turbocycle menu | ENTER TURBOCYCLE, LOOK, INVESTIGATE, USE METAL GEAR |
| ENTER TURBOCYCLE | 1; EXIT TURBOCYCLE (refused), FACTORY RUINS, GILLIAN'S HOME |
| FACTORY RUINS | drive and arrival (12 taps), EXIT TURBOCYCLE, arrival page (3 taps) |
| Factory menu | ENTER TURBOCYCLE (Gillian wants to leave; 2), LOOK, INVESTIGATE, POSSESSIONS, USE METAL GEAR |
| LOOK: BUILDING, SKY, AREA | 1 each |
| INVESTIGATE: BUILDING, AREA, MOTION DETECTOR | 1, 1, 2 |
| USE METAL GEAR: VIDEOPHONE | 5 the first time, 4 the second, then the scream (9 taps) |
| After the scream | ENTER replaces ENTER TURBOCYCLE |
| ENTER | 3, the way in, 2 inside; menu MOVE, LOOK, INVESTIGATE, LISTEN, POSSESSIONS, USE METAL GEAR |
| MOVE: ADVANCE | 1, then the next room (a figure in the rubble); MOVE offers ADVANCE, RETREAT |

| ADVANCE, ADVANCE | 2, a corridor; 1, then a figure on the floor (no INVESTIGATE yet); one more ADVANCE is a dead end |
| LOOK: BODY | close-up (2 taps), 2; INVESTIGATE appears |
| INVESTIGATE: GIBSON, CORPSE | 3; again 1 (RIGHT HAND appears); a third time a portrait scene (6 taps) that adds ORGANIC COMPOUNDS; a fourth 1, and CORPSE drops out |
| INVESTIGATE: GIBSON, CLOTHING | 1 (KEY); again 1 (SCRAP OF PAPER); a third time 1, nothing more |
| INVESTIGATE: RIGHT HAND | 2; adds HAIR and SKIN SAMPLE |
| ORGANIC COMPOUNDS, HAIR, SKIN SAMPLE | analyses on Metal Gear's screen with no text box: 8, 13, and 11 taps plus 1 page |
| INVESTIGATE: KEY, SCRAP OF PAPER, MOTION DETECTOR | 1, 1, 2 |
| LOOK: GROUND | 1; adds BLASTER |
| LOOK: KEY | 3; Metal Gear stores it as evidence |
| USE METAL GEAR after the analyses | VIDEOPHONE (still blocked), SAVE, REPORT ANALYSIS RESULTS |

A build pass along the route as far as the second factory room, with C taps
continuing to frame 120000, ran clean: 6 rounds, all 1,166 input events
applied, ending on the instruction budget with no typed stop.

| REPORT ANALYSIS RESULTS: HAIR, SKIN STRUCTURE, ORGANIC COMPOUNDS | 2, 2, 3; no event |
| RETREAT twice, LOOK LITTLE JOHN | 1 |
| INVESTIGATE LITTLE JOHN | 4; adds MEMORY CHIP |
| INVESTIGATE MEMORY CHIP | cutscene, 3 taps |
| ADVANCE twice back to Gibson | Metal Gear suggests searching his belongings |
| LOOK GROUND, BLASTER, KEY | 1, 3, 3 (Metal Gear stores the key) |
| INVESTIGATE SCRAP OF PAPER, then LOOK SCRAP OF PAPER | 1; 3 (Metal Gear stores it), then something runs across a doorway |
| ADVANCE | 3 at the dead end; menu LOOK, INVESTIGATE, LISTEN, POSSESSIONS, USE METAL GEAR (no MOVE) |
| LOOK FRONT | 1 (a cave-in); INVESTIGATE offers FRONT, DIRT AND SAND |
| INVESTIGATE DIRT AND SAND, then FRONT twice | 3 (adds EXIT), 1, 1, then Metal Gear picks up a faint sound; RETREAT appears |
| RETREAT | 1, then 3 in Gibson's corridor about the sound |
| LISTEN | 1: it sounds like a timer |
| RETREAT, RETREAT | 1 + 3 in the pipe room; 1 + 5 in the rubble room, the sound coming from Little John |
| LOOK LITTLE JOHN | the time bomb (2 taps), then 3 pages |

The gates in this stretch were hard to find by probing alone. The doorway
event needs the key and the scrap of paper stored as evidence, and storing the
scrap needs INVESTIGATE before LOOK. The order came from the Let's Play
Archive's screenshot LP of the Sega CD version, then each step was confirmed by
replay.

The route ends at the bomb reveal, where Metal Gear saves to SAVE 1 (about
frame 165,800).

### The first shooting scene, and routes chained by saves

MOVE > RETREAT from the bomb starts the first shooting scene. Metal Gear's
warnings play without input, the life bar appears about 520 frames after the
RETREAT page, and insectors close in from the eight positions round the centre
of a 3x3 grid (never the centre). With the joypad, A draws the blaster and shows
the grid, the held D-pad direction places the crosshair (released, it returns to
the centre), and each C tap fires once. Holding C does not auto-fire. Left
alone, Gillian dies in about 1,000 frames and the game offers CONTINUE
INVESTIGATION or QUIT INVESTIGATION.

An input script can't react to where the insectors appear, so the route's
`sweep HOLD FRAMES` step aims round the eight positions in turn with one C tap
at each. Each cardinal direction is held across three positions (diagonal,
itself, diagonal), so every change of aim is one press or release. Firing at
every other position loses.

| Sweep (frames per position) | From the save | From boot |
|---|---|---|
| 6, 8, 10 | lose | |
| 12 | win, low life | |
| 14 | lose | win |
| 16 | win, about 3/4 life (compact sweep) | lose |
| 18, 20, 24, 16 with 8 to 40 frames' delay | | lose |

Two things follow from that table. The insectors' pattern depends on the whole
history of the run, so a sweep that wins from the save loses from boot. And one
script from boot through the fight was 64,842 bytes, at segarecomp's 64 KiB and
4,096-event input-script limit, so the route could not have gone much further
anyway.

Hence two segments. [routes/act1-harry.route](../routes/act1-harry.route) ends
with Metal Gear saving to SAVE 1 at the bomb.
[routes/act1-factory.route](../routes/act1-factory.route) boots with that backup
RAM. On the title, START opens the INVESTIGATION FILE screen, and further
START presses load SNATCHER 1 by frame 4,600. It then plays the fight with the
16-frame sweep, the first aid (11 pages), MOVE > EXIT, and the escape as the
factory blows up. Probing from the save takes about a minute instead of about
25, which is what made the sweep tuning practical.

[patches/segarecomp/0006](../patches/segarecomp/0006-build-pass-segments-chained-by-backup-ram.patch)
lets one build cover both segments. `--extra-input-script` adds a segment.
Every build pass exports its backup RAM. When a segment's pass ends clean (no
frontier, no typed stop), the next segment boots with the backup RAM that pass
wrote, and the rounds go on with the same admissions. Only the last segment's
candidate is confirmed. build.bat passes `SNATCHER_ROUTE2` (default
routes\act1-factory.route) this way.

The first build with both segments ran clean in 7 rounds (about three hours).
Segment 0 settled in round 5 with no stop. The backup RAM it wrote was
byte-identical to the probe save, and segment 1's pass applied all 754 of its
input events with no stop and nothing new to admit.

### After the factory: Junker HQ, Napoleon, Jordan and Katrina

The second route now runs on past the explosion. With no input the game plays
the escape, the city, Mika in the lobby and the Chief's briefing (all voiced,
no text box), and the Chief's office menu is up by frame 19,200. Voiced
portrait scenes ignore C, so a route can tap through them or wait them out.
Pages with a text box always wait for C.

From there, in order:

| Where | Steps |
|---|---|
| Chief's office | MOVE > ENGINEERING ROOM: the Chief asks about the wound (8 pages), Engineering (1), then Harry and the memory chip play without text |
| Detective's Room | arrival (4); LOOK and INVESTIGATE NEAR DESK; INVESTIGATE DESK DRAWER (locked); POSSESSIONS > USE > KEY opens it; capsules (a voiced scene) and the disk, stored with LOOK DISK; INVESTIGATE LOCKER, COAT, CHESS PIECE; LOOK CHESS PIECE stores it |
| Engineering | LOOK PHOTO, LOOK HARRY (adds the brandy bottle), INVESTIGATE BRANDY BOTTLE (a number on the label) |
| Videophone | USE METAL GEAR > VIDEOPHONE > CALL, dial the number on a 3x4 keypad, START. Napoleon wants a password; ANSWER opens a letter grid, and REIGN is accepted. He names Alton Plaza; then DON'T CALL |
| Computer Room | USE JORDAN > USE CARD > LOAD I.D. FILE > ENTER NAME, first and last name with no space (KATRINAGIBSON): her file, with the detail her questions need |
| Front, Turbocycle | Mika (6 pages, then 15 more on ENTER TURBOCYCLE); GIBSON'S HOUSE and ALTON PLAZA are now on the Turbocycle list |
| Gibson's house | LOOK and INVESTIGATE HOUSE (adds KNOCK); KNOCK; TALK; POSSESSIONS > SHOW > JUNKER I.D.; ANSWER QUESTION > GIBSON'S AGE on the keypad (55); ANSWER QUESTION > ABOUT KATRINA on the letter grid: the type of mark (BIRTHMARK), its shape (HEART), where (THIGH). She opens the door, and her scene plays without text |

The route ends in Katrina's house with Metal Gear saving to SAVE 2, at about
frame 115,400 of the segment.

Some things that cost probes:

- The keypad and the letter grid wrap left and right and stop at the top and
  bottom. The letter grid needs about 90 frames between moves (it drops a move
  40 frames after another). Each entry starts some 400 frames after the screen
  opens.
- The keypad cursor is not always on 0. On the full path it starts on 5 (it
  seems to share the fight's crosshair, which ends centred). Dialling still
  works because the first moves are UP, which stop at the top row.
- Pages differ on a second visit: the Computer Room, Jordan's greeting and its
  I.D. file each have fewer pages the second time, and Katrina wants the I.D.
  shown again after a failed answer.
- A wrong answer to Katrina leaves the door shut, and Metal Gear suggests coming
  back. HEART and HEARTSHAPED are wrong as the first answer; the game asks
  type, shape and place in turn. The Jordan lookup counts whether it comes before
  or after she asks.
- Probe saves (Metal Gear SAVE at points along the way, loaded from the title's
  INVESTIGATION FILE screen with DOWN to the slot) made each probe a minute or
  two instead of up to ten. But a route probed from a save can still drift on
  the full path: on the full path a C near frame 55,560 during Napoleon's call
  is ignored, so the password typed as EIGN until the typing started 120 frames
  later. Only a replay from SAVE 1 settles a route.

The build with the extended second segment ran clean in 7 rounds. Segment 1's
pass applied all 1,580 input events with no stop, ran well past the route's
end, and wrote backup RAM byte-identical to the probe's SAVE 2.
