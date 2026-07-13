#!/usr/bin/env python3
"""End-to-end smoke test for tools/dap_adapter.py against stock VICE.

Plays VSCode: spawns the adapter on stdio, launches loop.p8 in the real
x64sc, and asserts the full debug session:

  stopOnEntry (line 14, start()) -> breakpoint 18 -> globals (counter,
  total) + evaluate + setVariable -> next -> 19 (step over accumulate())
  -> continue -> 18 -> stepIn -> inside accumulate() with locals (n, sum)
  -> stepOut -> back in start() -> continue -> 18 again -> disconnect
  (x64sc gone).

Requires a prior build:
  powershell -File build.ps1 examples\\loop.p8 -NoOpt
Run:  python test/dap_smoke.py
"""

import json
import os
import queue
import subprocess
import sys
import threading
import time

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ADAPTER = os.path.join(REPO, "tools", "dap_adapter.py")
PROGRAM = os.path.join(REPO, "examples", "loop.p8")


class DapClient:
    def __init__(self):
        self.proc = subprocess.Popen([sys.executable, ADAPTER],
                                     stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL)
        self.seq = 0
        self.incoming = queue.Queue()
        threading.Thread(target=self._read_loop, daemon=True).start()

    def _read_loop(self):
        out = self.proc.stdout
        while True:
            headers = b""
            while not headers.endswith(b"\r\n\r\n"):
                ch = out.read(1)
                if not ch:
                    return
                headers += ch
            length = int(headers.decode().split(":")[1].strip().split("\r\n")[0])
            self.incoming.put(json.loads(out.read(length)))

    def request(self, command, arguments=None):
        self.seq += 1
        msg = {"seq": self.seq, "type": "request", "command": command}
        if arguments is not None:
            msg["arguments"] = arguments
        data = json.dumps(msg).encode()
        self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
        self.proc.stdin.flush()
        return self.seq

    def wait(self, pred, what, timeout=60):
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("waiting for " + what)
            try:
                msg = self.incoming.get(timeout=remaining)
            except queue.Empty:
                continue
            if pred(msg):
                return msg

    def wait_response(self, req_seq, timeout=60):
        m = self.wait(lambda m: m.get("type") == "response"
                      and m.get("request_seq") == req_seq,
                      f"response {req_seq}", timeout)
        assert m["success"], f"request failed: {m.get('message')} / {m}"
        return m

    def wait_event(self, event, timeout=60):
        return self.wait(lambda m: m.get("type") == "event"
                         and m.get("event") == event, f"event {event}", timeout)


def check(cond, name):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)


def stack_line(c):
    rs = c.request("stackTrace", {"threadId": 1})
    frames = c.wait_response(rs)["body"]["stackFrames"]
    assert frames, "empty stack"
    f = frames[0]
    src = f.get("source", {}).get("path", "(none)")
    print(f"     top frame: {f['name']} at {os.path.basename(src)}:{f['line']}")
    return f


def main():
    c = DapClient()
    r = c.request("initialize", {"adapterID": "prog8"})
    body = c.wait_response(r).get("body", {})
    check(body.get("supportsConfigurationDoneRequest"), "initialize capabilities")

    launch_seq = c.request("launch", {
        "program": PROGRAM, "cwd": REPO, "stopOnEntry": True})
    c.wait_event("initialized", timeout=90)
    check(True, "launch -> initialized event (x64sc up, connect-halt done)")

    r = c.request("setBreakpoints", {
        "source": {"path": PROGRAM},
        "breakpoints": [{"line": 18}, {"line": 6}]})
    bps = c.wait_response(r)["body"]["breakpoints"]
    check(bps[0]["verified"] and bps[0]["line"] == 18,
          "breakpoint on line 18 verified")
    check(bps[1]["verified"] and bps[1]["line"] > 6,
          f"breakpoint on comment line 6 adjusted to {bps[1]['line']}")

    r = c.request("configurationDone")
    c.wait_response(r)
    c.wait_response(launch_seq)
    check(True, "configurationDone + launch responses")

    ev = c.wait_event("stopped", timeout=90)
    check(ev["body"]["reason"] == "entry", "stopOnEntry stop")
    f = stack_line(c)
    check(f["line"] == 14 and f["name"] == "start()",
          "entry stop is loop.p8:14 in start()")

    # the adjusted comment-line breakpoint landed on line 11 (counter's
    # init statement), which runs once at startup -- it hits before the
    # loop-body breakpoint on line 18 does
    r = c.request("continue", {"threadId": 1})
    c.wait_response(r)
    ev = c.wait_event("stopped", timeout=60)
    f = stack_line(c)
    check(ev["body"]["reason"] == "breakpoint" and f["line"] == 11,
          "init-statement breakpoint (line 11) hits first")

    r = c.request("continue", {"threadId": 1})
    c.wait_response(r)
    ev = c.wait_event("stopped", timeout=60)
    check(ev["body"]["reason"] == "breakpoint", "breakpoint stop reason")
    f = stack_line(c)
    check(f["line"] == 18, "stopped on line 18 (total = accumulate(counter))")

    # --- M3: variables (Globals) -----------------------------------------
    r = c.request("scopes", {"frameId": 1})
    scopes = c.wait_response(r)["body"]["scopes"]
    globals_scope = next((s for s in scopes if s["name"].startswith("Globals")), None)
    check(globals_scope is not None, f"scopes at bp: {[s['name'] for s in scopes]}")

    r = c.request("variables",
                  {"variablesReference": globals_scope["variablesReference"]})
    gvars = {v["name"]: v for v in c.wait_response(r)["body"]["variables"]}
    print(f"     globals: " + ", ".join(f"{n}={v['value']}"
          for n, v in gvars.items()))
    counter = int(gvars["counter"]["value"].split()[0])
    check("counter" in gvars and 0 <= counter <= 255,
          f"counter readable and plausible ({counter})")
    check("total" in gvars and gvars["total"]["type"] == "uword",
          "total present and typed uword")

    r = c.request("evaluate", {"expression": "counter", "context": "hover",
                               "frameId": 1})
    ev = c.wait_response(r)["body"]
    check(ev["result"].split()[0].isdigit(), f"hover evaluate counter = {ev['result']}")

    r = c.request("setVariable",
                  {"variablesReference": globals_scope["variablesReference"],
                   "name": "counter", "value": "100"})
    setr = c.wait_response(r)["body"]
    check(setr["value"].split()[0] == "100", f"setVariable counter -> {setr['value']}")

    # --- stepping: next (step over the accumulate() call) ----------------
    r = c.request("next", {"threadId": 1})
    c.wait_response(r)
    c.wait_event("stopped", timeout=60)
    f = stack_line(c)
    check(f["line"] == 19, "next: step over accumulate() -> line 19")

    r = c.request("continue", {"threadId": 1})
    c.wait_response(r)
    c.wait_event("stopped", timeout=60)
    f = stack_line(c)
    check(f["line"] == 18, "continue: back to line 18")

    # --- stepIn into accumulate(), locals --------------------------------
    r = c.request("stepIn", {"threadId": 1})
    c.wait_response(r)
    c.wait_event("stopped", timeout=60)
    f = stack_line(c)
    check(f["name"] == "accumulate()" and 30 <= f["line"] <= 33,
          "stepIn: inside accumulate()")

    r = c.request("scopes", {"frameId": 1})
    scopes = c.wait_response(r)["body"]["scopes"]
    locals_scope = next((s for s in scopes if s["name"] == "Locals"), None)
    check(locals_scope is not None, "Locals scope inside accumulate()")
    r = c.request("variables",
                  {"variablesReference": locals_scope["variablesReference"]})
    lvars = {v["name"]: v for v in c.wait_response(r)["body"]["variables"]}
    print(f"     locals: " + ", ".join(f"{n}={v['value']}" for n, v in lvars.items()))
    check("n" in lvars and "sum" in lvars, "accumulate locals n + sum")

    r = c.request("stepOut", {"threadId": 1})
    c.wait_response(r)
    c.wait_event("stopped", timeout=60)
    f = stack_line(c)
    check(f["name"] == "start()" and 18 <= f["line"] <= 21,
          "stepOut: back in start()")

    r = c.request("continue", {"threadId": 1})
    c.wait_response(r)
    ev = c.wait_event("stopped", timeout=60)
    f = stack_line(c)
    check(ev["body"]["reason"] == "breakpoint" and f["line"] == 18,
          "continue: hits line 18 again")

    r = c.request("disconnect", {"terminateDebuggee": True})
    c.wait_response(r)
    c.proc.wait(timeout=15)
    check(c.proc.returncode is not None, "adapter exited on disconnect")

    time.sleep(1)
    tasks = subprocess.run(["tasklist", "/FI", "IMAGENAME eq x64sc.exe"],
                           capture_output=True, text=True).stdout
    check("x64sc.exe" not in tasks, "x64sc terminated")
    print("DONE - DAP smoke test passed")


if __name__ == "__main__":
    main()
