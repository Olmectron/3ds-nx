#!/usr/bin/env python3
"""Combiner settings of Grezzo's CMB models, as the PICA register values tev_to_log.py reads from other model files.

CMB keeps a material's combiners in its own structures, with the GL enums of the 3DS's GL library (DMP), instead of the register writes the game sends: a 'mats' chunk of
fixed-size materials, each listing up to six indices into a table of 40-byte combiner entries that follows them. The layout is the public one open-source viewers read
(noclip.website's CMB parser among them); this reads only what a fragment state needs. A material's combiners are taken to fill the stages from stage 0, the rest passing
the previous stage on, and stage i reading PREVIOUS as its buffer input to be stage i - 1's buffer update bit.
"""
import struct

MATERIAL_SIZE = {6: 0x15C, 10: 0x16C, 12: 0x16C, 15: 0x16C}  # by the header's version word: the later ones add 0x10 bytes of stencil state
FIRST_CHUNK = 0x24
SOURCE = {0x8577: 0, 0x6210: 1, 0x6211: 2, 0x84C0: 3, 0x84C1: 4, 0x84C2: 5, 0x84C3: 6, 0x8579: 13, 0x8576: 14, 0x8578: 15}
COLOUR_OPERAND = {0x300: 0, 0x301: 1, 0x302: 2, 0x303: 3, 0x8580: 4, 0x8583: 5, 0x8581: 8, 0x8584: 9, 0x8582: 12, 0x8585: 13}
ALPHA_OPERAND = {0x302: 0, 0x303: 1, 0x8580: 2, 0x8583: 3, 0x8581: 4, 0x8584: 5, 0x8582: 6, 0x8585: 7,
                 0x300: 0, 0x301: 1}  # a colour operand on the alpha side: its alpha, as the library has no other reading for it
COMBINE = {0x1E01: 0, 0x2100: 1, 0x0104: 2, 0x8574: 3, 0x8575: 4, 0x84E7: 5, 0x86AE: 6, 0x86AF: 7, 0x6401: 8, 0x6402: 9}
SCALE = {1: 0, 2: 1, 4: 2}
BUFFER = {0x8578: 1, 0x8579: 0}  # PREVIOUS: the stage before wrote the buffer; PREVIOUS_BUFFER: it kept it
TEST = {0x200: 0, 0x207: 1, 0x202: 2, 0x205: 3, 0x201: 4, 0x203: 5, 0x204: 6, 0x206: 7}  # GL compare function -> the PICA's alpha test function
PASS = (0x000F000F, 0, 0, 0, 0)  # an unused stage: the previous stage's output


def models(b):
    """each CMB model in this memory, by its magic, version word and chunk table"""
    p = 0
    while (p := b.find(b'cmb ', p)) >= 0:
        at, p = p, p + 4
        if at % 4 or at + FIRST_CHUNK + 8 > len(b):
            continue
        size, version = struct.unpack_from('<II', b, at + 4)
        if version not in MATERIAL_SIZE or not FIRST_CHUNK < size <= len(b) - at:
            continue
        mats = struct.unpack_from('<I', b, at + FIRST_CHUNK + (8 if version > 6 else 4))[0]  # after the skeleton's, and from the second version on its quaternion chunk's
        if mats + 12 <= size and b[at + mats:at + mats + 4] == b'mats':
            yield version, b[at:at + size], mats
            p = at + size


def stage_words(e):
    """one 40-byte combiner entry as the five words of a stage's registers, None if a value isn't one CMB uses"""
    v = struct.unpack_from('<18H', e)
    try:
        src = sum(SOURCE[s] << 4 * k for k, s in enumerate(v[6:9])) | sum(SOURCE[s] << 16 + 4 * k for k, s in enumerate(v[12:15]))
        mod = sum(COLOUR_OPERAND[o] << 4 * k for k, o in enumerate(v[9:12])) | sum(ALPHA_OPERAND[o] << 12 + 4 * k for k, o in enumerate(v[15:18]))
        return (src, mod, COMBINE[v[0]] | COMBINE[v[1]] << 16, 0, SCALE[v[2]] | SCALE[v[3]] << 16), BUFFER[v[4]], BUFFER[v[5]]
    except KeyError:
        return None


def materials(b):
    """(the material's fragment lighting flag, its layer config, six stages of (source, operand, combine, colour, scale), {0xE0: buffer update, 0x104: alpha test}) of each CMB material"""
    for version, c, mats in models(b):
        n = struct.unpack_from('<I', c, mats + 8)[0]
        stride = MATERIAL_SIZE[version]
        table = mats + 12 + n * stride
        if n > 4096 or table > len(c):
            continue
        for i in range(n):
            m = mats + 12 + i * stride
            count = struct.unpack_from('<I', c, m + 0x120)[0]
            if not 1 <= count <= 6:
                continue
            got = []
            for j in struct.unpack_from(f'<{count}H', c, m + 0x124):
                e = table + 0x28 * j
                got.append(stage_words(c[e:e + 0x28]) if e + 0x28 <= len(c) else None)
            if None in got:
                continue
            upd = 0
            for k in range(1, count):
                if k <= 4:
                    upd |= got[k][1] << (8 + k - 1) | got[k][2] << (12 + k - 1)
            stages = [g[0] for g in got] + [PASS] * (6 - count)
            test = struct.unpack_from('<H', c, m + 0x132)[0]
            at = (1 | TEST.get(test, 1) << 4 | c[m + 0x131] << 8) if c[m + 0x130] else 0
            light = struct.unpack_from('<I', c, m + 0xE4)[0] - 0x62B0
            yield bool(c[m]), light if 0 <= light < 8 else None, stages, {0xE0: upd, 0x104: at}
