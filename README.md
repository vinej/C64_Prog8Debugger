# C64 Prog8 Debugger

**Goal: source-level debugging of [Prog8](https://github.com/irmen/prog8)
programs on the Commodore 64 in VSCode** — breakpoints on `.p8` lines,
step, inspect variables — the same experience the finished sibling
project [X16_Prog8Debugger](https://github.com/vinej/X16_Prog8Debugger)
delivers for the Commander X16, retargeted to the C64 and to **stock
VICE**:

```
VSCode ──DAP──► custom debug adapter ──VICE binary monitor (TCP 6502)──► x64sc
```

Status: **working, M0–M4 done and CLI-verified against stock VICE 3.9.**
Build an example with `build.ps1`, then F5 in VSCode (or run the headless
tests in `test\`). The toolchain is in place and gitignored — `prog8-sdk\`
(prog8c + 64tass), `emulator\` (VICE 3.9), and `box16\` (the fork, kept
only for protocol cross-checking). The engineering was a *port*: the
source map, DAP adapter and variable inspection came over from the X16
side largely unchanged; the target-specific work was the VICE
launch/attach handshake and monitor quirks (see the milestones).

## Why this is mostly a port

The X16 debugger is built on two facts that hold on **every** Prog8
target, the C64 included:

- prog8c embeds `; source: file.p8:NN` comments in its generated
  assembly (default; `-nosourcelines` disables) → asm line ↔ p8 line.
- `-asmlist` writes the 64tass listing with addresses → asm line ↔
  address.

Joining them gives the `.p8 line ↔ machine address` map — the moral
equivalent of DWARF's line table. `tools\p8map.py` (copied from the X16
repo) does the join and should run on a C64 build unchanged. Prog8 also
emits `<name>.vice-mon-list` (labels + `%breakpoint` entries) in VICE's
native format.

Prog8's C64 support is first-class: `prog8c -target c64` with a full
`c64/` standard library (verified with prog8c 12.2.1).

## What ports as-is vs. what needs C64 work

| Piece | Status for C64 |
| --- | --- |
| `tools\p8map.py` — source-map generator | **Copies unchanged** (target-agnostic). |
| `tools\dap_adapter.py` — DAP adapter | Copies; the launch/attach path needs a VICE handshake (see below). The DAP/variable logic is source-map-agnostic. |
| `tools\binmon.py` — VICE monitor client | Copies; **verify against stock VICE** (it was framed off the Box16 fork of VICE's monitor). This is task M0.5. |
| VSCode extension (`package.json`, `extension.js`, syntax, `.vscode\`) | Copies; retarget build to `-target c64`, rename the debug type. |
| Test program `bounce.p8` | **Rewrite for C64 hardware** — VIC-II sprites + SID, not VERA/PSG. Start with a tiny non-hardware `.p8` to prove stepping. |
| Emulator | **Stock VICE `x64sc.exe`**, not the Box16 fork. |
| `rom.bin` | **Not needed** — VICE bundles the C64 ROMs. |

Two Box16-fork behaviors the X16 adapter leans on are **absent in stock
VICE** and must be worked around here:

1. **RESET-holds-paused autostart** (breakpoints arm before code runs).
   On VICE use `-autostart` plus a monitor stop/checkpoint/resume
   handshake instead.
2. **`.dbj` in-core whole-line stepping** (one round-trip per line). Not
   in stock VICE — fall back to the adapter's **client-side
   per-instruction step loop** (already present as the fallback path).
   Correct, just slower per step.

Bank-aware checkpoints (a fork extension) are unnecessary: C64 Prog8
code lives in low RAM, so plain 16-bit checkpoints suffice.

## Toolchain (copied in, gitignored)

Binaries are copied into the repo but not committed. Sources:

All three are **already installed in this repo** (gitignored). Sources,
in case you need to refresh them:

| Folder / file | Version | Where to get it |
| --- | --- | --- |
| `prog8-sdk\prog8c.jar` | 12.2.1 | <https://github.com/irmen/prog8/releases> (copied from `x16_CDebugger\prog8-sdk\`) |
| `prog8-sdk\64tass.exe` | 1.60.3243 | <https://sourceforge.net/projects/tass64/files/> (copied from the SDK above) |
| `emulator\bin\x64sc.exe` (+ the full GTK3 distribution) | VICE 3.9 win64 | <https://sourceforge.net/projects/vice-emu/files/releases/binaries/windows/> (`GTK3VICE-3.9-win64.zip`, extracted here). VICE bundles the C64 ROMs — no separate `rom.bin`. |
| `box16\box16.exe` (+ `rom.bin`, DLLs) | fork `binary-monitor` | the Box16 fork from `X16_Prog8Debugger\emulator\`. **Not required for C64** — kept only for cross-checking the binary-monitor protocol against the reference the X16 adapter was written for. |

`prog8c` needs **Java 11+** (e.g. an [Adoptium](https://adoptium.net/)
JDK). Build the test program into `build\` (mirror the X16 repo's
`build.ps1`, changing the target):

```
java -jar prog8-sdk\prog8c.jar -target c64 -asmlist -out build examples\<prog>.p8
```

VICE with the binary monitor (default address `ip4://127.0.0.1:6502`,
verified listening on this install):

```
emulator\bin\x64sc.exe -binarymonitor -autostart build\<prog>.prg
```

## Installing the VSCode extension

The debugger is a local (unpackaged) extension. Link this repo into your
VSCode extensions folder, then reload VSCode. Its debug type is
**`prog8-c64`**, distinct from the sibling X16 extension's `prog8`, so the
two can be installed side by side without colliding.

```powershell
# junction works without admin (a symlink needs Developer Mode):
New-Item -ItemType Junction `
  -Path  "$env:USERPROFILE\.vscode\extensions\vinej.c64-prog8-debug" `
  -Target "C:\quartus\projects\C64_Prog8Debugger"
```

Then **Developer: Reload Window**. Open a `.p8`, press **F5** (or pick a
_Debug current .p8 in VICE_ config) — it builds with `-target c64` and
launches stock VICE.

## Milestones

All milestones are done and CLI-verified against stock VICE 3.9. Run the
tests (build first with `build.ps1`): `python test\dap_smoke.py`,
`python test\dap_multi.py`, `python tools\step_probe.py --launch`.

- [x] **M0 — source map generator:** `tools\p8map.py` runs unchanged on a
  C64 build; the reassembled PRG is byte-identical to prog8c's and the
  map's addresses match the listing.
- [x] **M0.5 — VICE monitor compatibility:** `tools\binmon.py` speaks to
  `x64sc -binarymonitor` as-is — same STX/API framing, command IDs,
  register IDs, MEMORY_GET / CHECKPOINT_SET bodies, STOPPED+RESUMED
  events. Two stock-VICE differences are handled in the client: (a)
  connecting halts the CPU and queues a STOPPED (drain it — see
  `binmon.discard_events`); (b) never send the fork's `bank=` on a
  checkpoint (low-RAM C64 code doesn't need it).
- [x] **M1 — proof of stepping:** `tools\step_probe.py` checkpoints a
  mapped `.p8` line in a running C64 program, hits it, maps PC → line,
  and steps until the line changes (client-side step loop).
- [x] **M2 — the DAP adapter:** `tools\dap_adapter.py` implements the
  VICE handshake: cmdline `-autostart` + **fast-connect** (connecting
  during cold boot halts the CPU before the program runs — the
  break-before-run window) + arm checkpoints + resume. Line breakpoints,
  step over/into/out, PC→line. **Note:** stock VICE's *temporary*
  checkpoint stops on every instruction (unlike the fork's
  auto-delete-on-hit), so the adapter uses normal checkpoints and deletes
  them by hand. Verified by `test\dap_smoke.py`.
- [x] **M3 — variables:** Locals/Globals scopes from the map's `p8v_*`
  variables, hover-evaluate and setVariable, batched MEMORY_GET reads.
  (Fixed a latent source-map bug: signed `byte`/`word` memory variables
  use 64tass `.char`/`.sint` directives, which `p8map.py` now parses.)
- [x] **M4 — polish:** multi-file (`%import`) programs and `%breakpoint`
  directive sync (`test\dap_multi.py`); a C64 `bounce` demo
  (`examples\bounce.p8`) — a hardware VIC-II sprite + SID, the
  counterpart of the X16 demo.

## References

- [X16_Prog8Debugger](https://github.com/vinej/X16_Prog8Debugger) — the
  finished template this port follows (read its `tools\` and `test\`).
- [Prog8 compiling docs](https://prog8.readthedocs.io/en/stable/compiling.html)
  — `-target c64`, `-asmlist`, `-nosourcelines`, `.vice-mon-list`,
  `-breakinstr`.
- [Prog8 C64 target / libraries](https://prog8.readthedocs.io/en/stable/targetsystem.html).
- [VICE emulator](https://vice-emu.sourceforge.io/) — `x64sc`,
  `-binarymonitor`; the binary monitor protocol is documented in VICE's
  manual and is the same protocol the Box16 fork implements.
