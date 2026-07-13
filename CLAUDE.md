# C64_Prog8Debugger — project context for Claude

## What this project is

Source-level debugging of **Prog8** programs on the **Commodore 64** in
VSCode, via a custom DAP adapter speaking the VICE binary monitor to
**stock VICE** (`x64sc.exe`). Read `README.md` first — it carries the
charter, what ports over unchanged, what has to be built for the C64,
and milestones M0–M4.

This is a **port of the finished sibling project**
`c:\quartus\projects\X16_Prog8Debugger` (Commander X16 / Box16 fork,
all milestones done). Same language, same compiler, same source-map
technique — different target (`-target c64`) and a different emulator
(real VICE instead of the Box16 fork). Do not reinvent: copy the X16
tools and adapt the target-specific edges.

## Relationship to the sibling projects (important)

- `c:\quartus\projects\X16_Prog8Debugger` — **the template**. Finished
  M0–M4: `tools\p8map.py` (source-map generator), `tools\binmon.py`
  (VICE binary-monitor client), `tools\dap_adapter.py` (the DAP adapter,
  deliberately source-map-agnostic), `tools\step_probe.py`, plus the
  VSCode extension wiring (`package.json`, `extension.js`,
  `.vscode\{launch,tasks}.json`, `build.ps1`) and headless tests
  (`test\dap_smoke.py`, `test\dap_multi.py`). Read those before writing
  anything here.
- `c:\quartus\projects\x16_CDebugger` — the six-toolchain X16 repo; its
  `prog8-sdk\` (prog8c.jar 12.2.1 + 64tass.exe, gitignored) is the
  toolchain you copy. prog8c needs **Java 11+**; use
  `C:\Program Files\Eclipse Adoptium\jdk-21.0.3.9-hotspot\bin\java.exe`
  (system default java is 1.8 — too old).
- `c:\quartus\projects\X16_BasicDebugger` — BASIC V2 debugger; shares
  the ecosystem and the "one adapter, pluggable source-map providers"
  idea. Coordinate, don't fork the adapter design.

## Verified facts (do not re-derive)

- **Prog8 targets the C64 first-class.** `prog8c.jar` v12.2.1 accepts
  `-target c64` (help lists `c64,c128,cx16,pet32,virtual`), and the
  embedded library has a full `c64/` tree (`c64/textio.p8`,
  `c64/syslib.p8`, …). Confirmed 2026-07-12 with the SDK in the X16
  repo.
- The source-map technique is **target-agnostic**: prog8c emits
  `; source: file.p8:NN` comments in the generated asm (default; off
  with `-nosourcelines`) and `-asmlist` writes the 64tass listing with
  addresses. `p8map.py` joins them — nothing X16-specific. It should
  run on a C64 build unchanged.
- prog8c also writes `<name>.vice-mon-list` (labels + `%breakpoint`
  entries) — this is literally VICE's own format, so it loads into
  `x64sc` directly.
- **VICE bundles the C64 ROMs** (KERNAL/BASIC/CHARGEN). Unlike the X16
  project there is **no `rom.bin` to supply** — only the `x64sc.exe`
  install.
- **VICE 3.9 is installed here** at `emulator\bin\x64sc.exe` (gitignored).
  Launched with `-binarymonitor` it opens the monitor on
  `ip4://127.0.0.1:6502` — confirmed listening 2026-07-12. The toolchain
  (`prog8-sdk\`) and the Box16 fork (`box16\`, for protocol
  cross-checking only) are also copied in and gitignored.

## Verified for C64 (M0–M4 done, 2026-07-12)

These were the open risks; all resolved and CLI-verified against stock
VICE 3.9. Details in the README milestones and code comments.

- **binmon.py against stock VICE:** wire-compatible as-is — same framing,
  command IDs, register IDs, MEMORY_GET/CHECKPOINT_SET bodies, and
  STOPPED/RESUMED events. Three behaviors differ from the fork and are
  handled in `binmon.py`/`dap_adapter.py`: connecting halts the CPU and
  queues a STOPPED (drain it); a *temporary* checkpoint stops on every
  instruction (use normal checkpoints, delete by hand); CMD_AUTOSTART is
  unreliable (use cmdline `-autostart`).
- **Launch / attach handshake:** no RESET-holds-paused on stock VICE.
  The adapter uses cmdline `-autostart` + **fast-connect during cold
  boot** (connecting halts the CPU before the program runs — the
  break-before-run window) + arm checkpoints + resume. Line stepping uses
  the client-side per-instruction step loop. Always pass `-config` to
  isolate from the user's global VICE ini.
- **Bank-aware checkpoints:** dropped, as planned — plain 16-bit
  checkpoints, no trailing `bank=` (C64 code is low-RAM).
- **Source-map fix found during M4:** signed `byte`/`word` memory
  variables use 64tass `.char`/`.sint` directives; `p8map.py` was
  extended to parse them (they were silently dropped, e.g. bounce's
  `pos_x`/`dir_x`).

## Porting strategy (recommended order)

1. `prog8-sdk\`, `emulator\` (VICE), and `box16\` are already installed
   and gitignored. Still to copy from `X16_Prog8Debugger`: `tools\`,
   `test\`, `build.ps1`, `.vscode\`, `package.json`, `extension.js`, and
   the language files.
2. Change the build to `-target c64` (in `build.ps1`).
3. Write a tiny C64 test `.p8` (a loop + a couple of variables) — enough
   to exercise stepping without hardware. Port the `bounce` demo to C64
   hardware (VIC-II sprites + SID, not VERA/PSG) later, as polish.
4. M0.5: point `binmon.py` at `x64sc -binarymonitor`, fix framing/version
   gaps. Then M1 (step_probe), M2 (adapter launch/attach for VICE), M3
   (variables — same map), M4 (multi-file).

## User workflow preferences

- GitHub user `vinej`; projects go public there. Commit/push only after
  the user confirms things work (or after Claude-side CLI verification
  for non-interactive pieces).
- Third-party binaries are copied INTO the repo but gitignored, with a
  README table telling users where to get them.
- Claude verifies CLI-first; interactive VSCode tests are handed to the
  user with precise steps.
- This repo: fresh folder, no git yet, no GitHub remote yet.
