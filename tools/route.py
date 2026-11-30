#!/usr/bin/env python3
"""Compile a Snatcher menu route into a segarecomp input script.

A route file holds one step per line (# starts a comment):

  at FRAME:DUR:BUTTONS            absolute press (prefix steps, e.g. the title menu)
  every START:END:STEP:DUR:BUTTONS absolute repeated tap
  clock FRAME                     set the running clock (frame the next menu is ready)
  nav [GAP] KEY...                cursor moves, GAP (default NAV_GAP) frames apart; the name entry grid drops a move 40 frames after another
  sel                             press C on the highlighted item, then wait SEL_WAIT
  text N                          N C taps, TEXT_GAP apart (one per text page), then wait TEXT_GAP
  tap N                           N C taps like `text` without the closing wait (a menu pick inside a tap run)
  wait N                          advance the clock N frames
  measure N                       N taps like `text`, and print a capture onset just before each tap
  press BUTTONS [DUR]             one tap of BUTTONS (comma list) at the clock, which does not move
  sweep HOLD FRAMES               shooting scene: aim at the 8 positions in turn, HOLD frames each, tapping C
                                  once at each, for FRAMES frames; the clock moves FRAMES

The game only advances text on C, and C on a menu reselects the highlighted item, so every action needs
its exact page count: `measure` with --capture-onset finds it (canon_sheet.py tiles the frames).

usage: route.py ROUTE OUT.txt   -> prints the end frame and the measure onsets
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

NAV_GAP, NAV_DUR = 40, 3
SEL_WAIT, TAP_DUR = 160, 4
TEXT_GAP = 220


def sweep(start, hold, frames):
    """Aim round the 8 positions (U, UR, R, DR, D, DL, L, UL), HOLD frames each, tapping C once per position.

    Each cardinal direction is held across three positions (diagonal, itself, diagonal), so the aim changes
    with a single press or release; that keeps the script well under segarecomp's 4,096-event limit.
    Holding C does not auto-fire, and firing every other position loses the fight.
    """
    n = frames // hold
    out = []
    for name, first in (("UP", 7), ("RIGHT", 1), ("DOWN", 3), ("LEFT", 5)):
        for s in range(first - 8, n, 8):
            a, b = max(s, 0), min(s + 3, n)
            if b > a:
                out.append(f"{start + a * hold}:{(b - a) * hold - (1 if b == n else 0)}:{name}")
    out += [f"{start + i * hold + hold // 2}:2:C" for i in range(n)]
    return out


def compile_route(lines):
    presses, onsets, clock = [], [], 0
    for raw in lines:
        line = raw.split("#", 1)[0].split()
        if not line:
            continue
        op, args = line[0], line[1:]
        if op == "at":
            presses.append(args[0])
        elif op == "every":
            presses.append("every:" + args[0])
        elif op == "clock":
            clock = int(args[0])
        elif op == "nav":
            gap = NAV_GAP
            if args and args[0].isdigit():
                gap, args = int(args[0]), args[1:]
            for key in args:
                presses.append(f"{clock}:{NAV_DUR}:{key}")
                clock += gap
        elif op == "sel":
            presses.append(f"{clock}:{TAP_DUR}:C")
            clock += SEL_WAIT
        elif op in ("text", "measure", "tap"):
            for _ in range(int(args[0])):
                clock += TEXT_GAP
                if op == "measure":
                    onsets.append(clock - 5)
                presses.append(f"{clock}:{TAP_DUR}:C")
            if op != "tap":
                clock += TEXT_GAP
        elif op == "press":
            presses.append(f"{clock}:{args[1] if len(args) > 1 else TAP_DUR}:{args[0]}")
        elif op == "sweep":
            hold, frames = int(args[0]), int(args[1])
            presses += sweep(clock, hold, frames)
            clock += frames
        elif op == "wait":
            clock += int(args[0])
        else:
            raise SystemExit(f"unknown step: {raw.strip()}")
    return presses, onsets, clock


def main() -> int:
    src, out = sys.argv[1], sys.argv[2]
    presses, onsets, clock = compile_route(Path(src).read_text().splitlines())
    import make_input_script
    sys.argv = ["make_input_script.py", out, *presses]
    rc = make_input_script.main()
    print(f"end {clock}")
    if onsets:
        print("onsets " + " ".join(map(str, onsets)))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
