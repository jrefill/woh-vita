@ Source of patch_mods() in tools/woh_vita_build.py. The addresses belong to the runner that
@ EXPECTED_RUNNER_SHA256 names. Build with vitasdk:
@   arm-vita-eabi-as -o mods.o vita/mods.s
@   arm-vita-eabi-ld -e 0 -o mods.elf mods.o --section-start=.cave=0x45d200
@     --section-start=.dir=0x43f1a8 --section-start=.find=0x331d6c --section-start=.exit=0x35e8b8
@     --section-start=.read=0x365ba8 --section-start=.exists=0x366254
@   arm-vita-eabi-objcopy -O binary -j .cave mods.elf cave.bin   (and the others)
.syntax unified
.arch armv7-a
.arm
.equ ERRNO, 0x676e50
.equ SCANDIR, 0x67dc20
.equ FOPEN, 0x676f60
.equ FSEEK, 0x67d7f0
.equ FGETPOS, 0x67ef00
.equ FCLOSE, 0x67cb00
.section .cave,"ax"
@ scandir after clearing errno
scan:
    push {r0-r4, lr}
    bl ERRNO
    mov r1, #0
    str r1, [r0]
    pop {r0-r4, lr}
    b SCANDIR
@ ReadPNGFile's exit: r0 pixels, r9 &width, r8 &height; r4-r9 and lr are restored below
keys:
    ldr r9, [r9]
    ldr r8, [r8]
    muls r8, r9, r8
    ble 2f
    movw r1, #0x40ff
    movt r1, #0xffff
    movw r2, #0x00c0
    movt r2, #0xffc0
    movw r3, #0xff40
    movt r3, #0xffff
    movw r4, #0xaaaa
    movt r4, #0xffaa
    movw r5, #0x5555
    movt r5, #0xff55
    movw r6, #0xa7ec
    movt r6, #0xffae
    mov r7, r0
1:  ldr lr, [r7]
    cmp lr, r1
    moveq lr, r4
    cmp lr, r2
    moveq lr, r5
    cmp lr, r3
    moveq lr, r6
    str lr, [r7], #4
    subs r8, r8, #1
    bne 1b
2:  sub sp, fp, #24
    pop {r4, r5, r6, r7, r8, r9, fp, pc}
@ fopen that refuses folders: the Vita opens them and gives -1 as their size
open:
    push {r4, lr}
    sub sp, sp, #8
    bl FOPEN
    movs r4, r0
    beq 4f
    mov r1, #0
    mov r2, #2
    bl FSEEK
    mov r0, r4
    mov r1, sp
    bl FGETPOS
    ldr r1, [sp]
    mov r0, r4
    cmp r1, #0
    blt 3f
    mov r1, #0
    mov r2, #0
    bl FSEEK
    b 4f
3:  bl FCLOSE
    mov r4, #0
4:  mov r0, r4
    add sp, sp, #8
    pop {r4, pc}
.section .dir,"ax"
@ DirectoryExists(path)
    push {r4, lr}
    sub sp, sp, #8
    add r1, sp, #4
    adr r2, none
    mov r3, #0
    bl scan
    mvn r0, r0
    lsr r0, r0, #31
    add sp, sp, #8
    pop {r4, pc}
none:
    mov r0, #0
    bx lr
.section .find,"ax"
    bl scan
.section .exit,"ax"
    b keys
.section .read,"ax"
    bl open
.section .exists,"ax"
    bl open
