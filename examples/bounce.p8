; =====================================================================
; C64 bounce example -- Prog8
; =====================================================================
; A hardware VIC-II sprite bouncing around the screen, driven by
; 8.8-style fixed-point velocity, with AABB collision against a target
; box drawn on the text layer.
;
; Sound: a SID blip on every wall bounce (voice 1, triangle, gated). The
; border flashes on each bounce. When the sprite enters the target box
; the box is repainted red and a SID tone (voice 2, sawtooth) plays whose
; pitch depends on where the ball came in; both are cleared on exit.
;
; Exercises for the debugger: VSYNC frame lock, hardware sprite, SID,
; fixed-point movement, AABB collision, nested subs with locals -- the
; C64 counterpart of the X16 bounce demo.
;
; Build (see .vscode/tasks.json):
;   java -jar prog8c.jar -target c64 -asmlist -out build examples/bounce.p8
;
; Press any key to stop.
; =====================================================================

%import textio
%import syslib
%zeropage basicsafe

main {
    ; hardware sprite 0; 24x21 image assembled into the cassette buffer
    ; ($0340), so the sprite pointer is $0340 / 64 = 13
    const uword SPR_MEM  = $0340
    const ubyte SPR_PTR  = 13

    ; play area in sprite pixel coordinates (sprite origin is top-left,
    ; the visible screen starts around x=24, y=50)
    const word MIN_X = 24
    const word MAX_X = 320
    const word MIN_Y = 50
    const word MAX_Y = 229
    const word SPR_W = 24
    const word SPR_H = 21

    ; small target box centered on the 40x25 text screen, and the pixel
    ; rectangle it covers (col*8+24, row*8+50)
    const ubyte BOX_W   = 4
    const ubyte BOX_H   = 3
    const ubyte BOX_COL = (40 - BOX_W) / 2       ; = 18
    const ubyte BOX_ROW = (25 - BOX_H) / 2       ; = 11
    const word  BOX_X1  = BOX_COL as word * 8 + 24
    const word  BOX_Y1  = BOX_ROW as word * 8 + 50
    const word  BOX_X2  = BOX_X1 + BOX_W as word * 8 - 1
    const word  BOX_Y2  = BOX_Y1 + BOX_H as word * 8 - 1

    ; position in pixels, velocity as integer + 1/256 fraction parts
    word  pos_x = 160
    word  pos_y = 120
    byte  dir_x = 1                     ; +1 or -1
    byte  dir_y = 1
    ubyte @shared vint_x  = 2           ; velocity, integer pixels/frame
    ubyte @shared vfrac_x = 80          ; velocity fraction (@shared: never
    ubyte @shared vint_y  = 1           ;  written again -> without @shared
    ubyte @shared vfrac_y = 150         ;  prog8c folds these into consts)
    ubyte acc_x = 0                     ; fraction accumulators
    ubyte acc_y = 0

    ubyte blip_timer = 0                ; SID blip gate-off countdown
    bool  in_box = false
    uword bounces = 0

    sub start() {
        txt.clear_screen()
        txt.print("prog8 c64 bounce - any key stops\n")
        build_sprite()
        draw_box()

        c64.SP0COL = 7                  ; sprite 0 = yellow
        c64.SPRPTR0 = SPR_PTR
        c64.SPENA = %00000001           ; enable sprite 0

        c64.MVOL = 15                   ; SID master volume
        c64.AD1 = $08                   ; voice 1: fast attack, short decay
        c64.SR1 = $00
        c64.AD2 = $3a                   ; voice 2: slower attack/decay
        c64.SR2 = $00

        repeat {
            sys.waitvsync()
            move_axis_x()
            move_axis_y()
            update_sprite()
            check_box()
            decay_blip()
            if peek($00c6) != 0         ; keys waiting in the buffer
                break
        }

        c64.SPENA = 0
        c64.MVOL = 0
        txt.nl()
        txt.print("bounces: ")
        txt.print_uw(bounces)
        txt.nl()
    }

    sub move_axis_x() {
        ; 8.8-ish fixed point: accumulate the fraction, carry into pixels
        uword acc = acc_x as uword + vfrac_x
        acc_x = lsb(acc)
        word step = (vint_x + msb(acc)) as word
        if dir_x < 0
            step = -step
        pos_x += step
        if pos_x <= MIN_X {
            pos_x = MIN_X
            dir_x = 1
            blip(2000)
        } else if pos_x >= MAX_X {
            pos_x = MAX_X
            dir_x = -1
            blip(2000)
        }
    }

    sub move_axis_y() {
        uword acc = acc_y as uword + vfrac_y
        acc_y = lsb(acc)
        word step = (vint_y + msb(acc)) as word
        if dir_y < 0
            step = -step
        pos_y += step
        if pos_y <= MIN_Y {
            pos_y = MIN_Y
            dir_y = 1
            blip(1500)
        } else if pos_y >= MAX_Y {
            pos_y = MAX_Y
            dir_y = -1
            blip(1500)
        }
    }

    sub update_sprite() {
        c64.SP0X = lsb(pos_x as uword)
        if pos_x >= 256                 ; 9th X bit for the right half
            c64.MSIGX = %00000001
        else
            c64.MSIGX = 0
        c64.SP0Y = lsb(pos_y as uword)
    }

    sub blip(uword freq) {
        bounces++
        blip_timer = 8
        c64.FREQ1 = freq
        c64.CR1 = %00010001             ; triangle + gate on
        c64.EXTCOL = 1                  ; flash the border white
    }

    sub decay_blip() {
        if blip_timer != 0 {
            blip_timer--
            if blip_timer == 0 {
                c64.CR1 = %00010000     ; gate off
                c64.EXTCOL = 14         ; restore light-blue border
            }
        }
    }

    sub check_box() {
        ; AABB overlap of the sprite rectangle vs the target box
        bool hit = pos_x + SPR_W - 1 >= BOX_X1 and pos_x <= BOX_X2
               and pos_y + SPR_H - 1 >= BOX_Y1 and pos_y <= BOX_Y2
        if hit and not in_box {
            in_box = true
            paint_box(2)                ; red
            c64.FREQ2 = 800 + lsb(pos_x as uword) as uword
            c64.CR2 = %00100001         ; sawtooth + gate on
        } else if not hit and in_box {
            in_box = false
            paint_box(6)                ; blue
            c64.CR2 = %00100000         ; gate off
        }
    }

    sub draw_box() {
        ; solid box of reverse-space chars ($a0) in blue on the text layer
        ; (screen RAM $0400, color RAM $d800, 40 cells per row)
        ubyte row
        for row in BOX_ROW to BOX_ROW + BOX_H - 1 {
            uword offset = row as uword * 40 + BOX_COL
            ubyte col
            for col in 0 to BOX_W - 1 {
                poke($0400 + offset, $a0)
                poke($d800 + offset, 6)
                offset++
            }
        }
    }

    sub paint_box(ubyte colr) {
        ; recolor only the box cells (color RAM $d800)
        ubyte row
        for row in BOX_ROW to BOX_ROW + BOX_H - 1 {
            uword offset = row as uword * 40 + BOX_COL
            repeat BOX_W {
                poke($d800 + offset, colr)
                offset++
            }
        }
    }

    sub build_sprite() {
        ; a small round ball drawn inside the 24x21 sprite: set a pixel
        ; when it lies within radius R of the sprite centre (12, 10).
        ; 3 bytes per row, into SPR_MEM.
        const byte CX = 12
        const byte CY = 10
        const word R2 = 30              ; radius^2 (~5.5px -> ~11px ball)
        uword dest = SPR_MEM
        ubyte row
        for row in 0 to 20 {
            word dy = row as byte - CY as word
            ubyte b
            for b in 0 to 2 {
                ubyte bits = 0
                ubyte bit
                for bit in 0 to 7 {
                    word dx = (b * 8 + bit) as byte - CX as word
                    bits <<= 1
                    if dx * dx + dy * dy <= R2
                        bits |= 1
                }
                poke(dest, bits)
                dest++
            }
        }
    }
}
