#!/usr/bin/env python3
"""M1: proof of source-level stepping over the VICE binary monitor.

Using the M0 source map (p8map.py), this probe:
  1. sets an exec checkpoint on the address of a given .p8 line,
  2. waits for the running program to hit it,
  3. maps the stop PC back to the .p8 line (must round-trip),
  4. steps (step-over, so jsr = one step) until the mapped line changes,
  5. removes the checkpoint and resumes.

Attach mode (default) expects x64sc already running:
  x64sc.exe -config emulator\\vice-c64debug.ini -binarymonitor -autostart build\\loop.prg

Or let the probe run the whole thing: --launch [--x64sc EXE].

Typical use against the loop demo (line 16 = counter++, executed every
iteration):
  python tools/step_probe.py --map build\\loop.p8map.json --line 16 --launch
"""

import argparse
import os
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from binmon import Monitor, ensure_config
from p8map import SourceMap

REPO = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".."))
DEF_MAP = os.path.join(REPO, "build", "loop.p8map.json")
DEF_PRG = os.path.join(REPO, "build", "loop.prg")
DEF_X64SC = os.path.join(REPO, "emulator", "bin", "x64sc.exe")
# Isolate VICE from the user's global config (a newer VICE version there
# triggers a "config file version mismatch" popup; -config keeps us on a
# repo-local, throwaway settings file instead).
DEF_CONFIG = os.path.join(REPO, "emulator", "vice-c64debug.ini")


def fmt(smap, pc):
    e = smap.addr_to_entry(pc)
    if e is None:
        return f"${pc:04x} -> (unmapped)"
    return f"${pc:04x} -> {e['file']}:{e['line']}  {e['text']}"


def wait_for_port(host, port, timeout=25.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            socket.create_connection((host, port), timeout=1).close()
            return
        except OSError:
            time.sleep(0.5)
    raise TimeoutError(f"monitor port {host}:{port} never opened")


def launch_vice(x64sc, prg, config, host, port):
    ensure_config(config)
    # -config must be first or VICE ignores it and loads the global ini
    # (see dap_adapter.req_launch and binmon.VICE_CONFIG_TEXT).
    cmd = [x64sc, "-config", config, "-binarymonitor",
           "-binarymonitoraddress", f"ip4://{host}:{port}",
           "-autostart", os.path.abspath(prg)]
    print(f"launching {os.path.basename(x64sc)} ...")
    proc = subprocess.Popen(cmd, cwd=os.path.dirname(x64sc),
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    wait_for_port(host, port)
    return proc


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--map", default=DEF_MAP, help="p8map.json from p8map.py")
    ap.add_argument("--file", default="loop.p8", help=".p8 file (suffix match)")
    ap.add_argument("--line", type=int, default=16, help=".p8 line to break on")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=6502)
    ap.add_argument("--launch", action="store_true",
                    help="launch x64sc with the PRG instead of attaching")
    ap.add_argument("--x64sc", default=DEF_X64SC)
    ap.add_argument("--config", default=DEF_CONFIG)
    ap.add_argument("--prg", default=DEF_PRG)
    ap.add_argument("--keep", action="store_true",
                    help="with --launch: leave x64sc running afterwards")
    ap.add_argument("--max-steps", type=int, default=200)
    args = ap.parse_args()

    smap = SourceMap.load(args.map)
    entry = smap.line_to_entry(args.file, args.line)
    if entry is None:
        adjusted = smap.next_mapped_line(args.file, args.line)
        if adjusted is None:
            sys.exit(f"{args.file}:{args.line} has no mapped statement")
        print(f"{args.file}:{args.line} is not a statement; "
              f"adjusted to line {adjusted['line']} (as a DAP adapter would)")
        entry = adjusted
    addr = entry["addr"]
    print(f"target {entry['file']}:{entry['line']} -> ${addr:04x}   "
          f"[{entry['text']}]")

    vice = None
    if args.launch:
        vice = launch_vice(args.x64sc, args.prg, args.config,
                           args.host, args.port)

    mon = Monitor(args.host, args.port)
    ok = False
    try:
        mon.ping()
        cp = mon.checkpoint_set(addr)   # exec, low RAM, no bank needed
        # Stock VICE stopped the CPU on connect and queued a STOPPED; drop
        # it so wait_stopped() below returns the real checkpoint hit.
        mon.discard_events()
        mon.resume()
        print(f"checkpoint {cp} set, waiting for hit ...")
        pc = mon.wait_stopped(timeout=60)
        print(f"HIT  {fmt(smap, pc)}")
        hit = smap.addr_to_entry(pc)
        if pc != addr or hit is None or hit["addr"] != addr:
            raise AssertionError("stop PC did not round-trip to the target line")
        if hit["line"] != entry["line"]:
            print(f"  (address shared with {hit['file']}:{hit['line']}; "
                  "stepping until the line leaves that one)")
            entry = hit

        print("stepping (step-over) until the line changes:")
        steps = 0
        while steps < args.max_steps:
            pc = mon.advance(step_over=True)
            steps += 1
            cur = smap.addr_to_entry(pc)
            print(f"  step {steps}: {fmt(smap, pc)}")
            if cur is not None and (cur["line"] != entry["line"]
                                    or cur["file"] != entry["file"]):
                print(f"LINE CHANGED after {steps} step(s): "
                      f"{entry['line']} -> {cur['line']}")
                ok = True
                break
        else:
            raise AssertionError(f"line never changed in {args.max_steps} steps")

        mon.checkpoint_delete(cp)
        mon.resume()
        print("checkpoint removed, program resumed")
    finally:
        mon.close()
        if vice is not None and not args.keep:
            vice.terminate()
            try:
                vice.wait(timeout=5)
            except subprocess.TimeoutExpired:
                vice.kill()
            print("x64sc terminated")

    print("M1 PASS" if ok else "M1 FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
