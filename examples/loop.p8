; Tiny non-hardware C64 test program: a counting loop with a couple of
; block variables plus a subroutine with locals -- enough to exercise
; breakpoints, stepping (over/into/out) and variable inspection at both
; Globals and Locals scope without touching VIC-II/SID. Runs forever so
; the debugger can attach and step at leisure.

%import textio
%zeropage basicsafe

main {
    ubyte counter = 0
    uword total = 0

    sub start() {
        txt.print("c64 prog8 debug test\n")
        repeat {
            counter++
            total = accumulate(counter)
            txt.print_ub(counter)
            txt.spc()
            txt.print_uw(total)
            txt.nl()
            if counter == 200 {
                counter = 0
                total = 0
            }
        }
    }

    sub accumulate(ubyte n) -> uword {
        uword sum = total
        sum += n
        return sum
    }
}
