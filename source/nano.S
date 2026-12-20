/* NS36 V3.8, Xbox BLE event filter + short report handling.
 * Thumb-2. The section uses offsets from 0x10000000; extract ONLY the two
 * indicated ranges. Never load this entire section onto a device.
 * Resulting object must have no relocations in .text. */
.syntax unified
.cpu cortex-m3
.thumb
.text
.org 0x106bc
.Linput:                           /* Existing gamepad dispatcher */
.org 0x17860
/* r0 = active HID service, r4 = copied notification, r5 = BLE link.
 * Stay inside the original instruction window. Keep the descriptor table
 * lookup and the three old report handles. Ignore sub-15-byte input. */
filter_start:
    ldrh r1, [r0, #62]             /* discovery count */
    adds r0, #14                  /* 6-byte {id,type,value_handle,cccd} */
    ldrh r3, [r4, #4]             /* ATT notification value handle */
.Lscan:
    subs r1, #1
    blo .Lcleanup
    ldrh r2, [r0, #2]
    cmp r2, r3
    beq .Lmatched
    adds r0, #6
    b .Lscan
.Lmatched:
    ldrh r3, [r4, #6]             /* payload length, with no HID ID byte */
    cmp r3, #15
    blo .Lcleanup
    bhi .Llegacy
    cmp r2, #0x25                 /* observed Xbox Nano gamepad */
    bne .Llegacy
    ldrh r1, [r0]
    subs r1, #255                 /* 0x0101 - 255 = 2; avoids extra literal */
    cmp r1, #2                    /* Report ID 1, Input 1 */
    beq .Lsubmit
.Llegacy:                         /* excludes 0x25 if metadata mismatched */
    cmp r2, #0x1e
    beq .Lsubmit
    cmp r2, #0x30
    beq .Lsubmit
    cmp r2, #0x36
    bne .Lcleanup
.Lsubmit:
    movs r1, #0
    mov r0, r5
    ldr r2, [r4, #8]
    bl .Linput
.Lcleanup:
filter_end:
    /* Fall through into original resource cleanup at 0x1001789e. */
.org 0x1b63a
/* V3.8 specific. r2 remains length across the preceding local hat function
 * at 0x1001191c: each path uses r0/r1 only. r0 is hat, bits 20..23, and r6
 * holds a 16-bit button mask. For a Nano both bit 16 and Share stay zero.
 * Longer reports still take Share from bit zero of payload byte 15. */
buttons_start:
    orrs r0, r6
    cmp r2, #16
    blo .Lstore
    ldrb r1, [r5, #15]
    bfi r0, r1, #16, #1
.Lstore:
buttons_end:
    /* Fall through into original state write at 0x1001b646. */
