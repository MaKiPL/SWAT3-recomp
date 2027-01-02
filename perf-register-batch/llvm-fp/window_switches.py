"""Jump tables in the message handler of the supported SWAT 3 GOG build."""

import struct


TABLES = {
    # Guest instruction address: (table address, number of destinations).
    0x5580F6: (0x558CE0, 6),
    0x55825E: (0x558D7C, 5),
    0x55827C: (0x558D9C, 7),
    0x558367: (0x558DE0, 6),
    0x558452: (0x558E20, 7),
    0x558562: (0x558E64, 5),
    0x5585F3: (0x558E98, 6),
    0x558618: (0x558EB0, 5),
    0x558636: (0x558ED0, 7),
    0x558721: (0x558F14, 6),
    0x55880C: (0x558F54, 7),
    0x55891C: (0x558F98, 5),
    0x558A9E: (0x558FCC, 12),
}


def load_tables(image, base, lo, hi):
    switches = {}
    for pc, (table, count) in TABLES.items():
        instruction = image[pc-base:pc-base+7]
        size = count * 4
        if not (
            lo <= pc < hi and lo <= table <= hi-size
            and instruction[:2] == b"\xff\x24"
            and instruction[2] & 0xC7 == 0x85
            and struct.unpack_from("<I", instruction, 3)[0] == table
        ):
            raise ValueError(f"{pc:#x}: unexpected guest switch instruction")
        targets = struct.unpack_from(f"<{count}I", image, table-base)
        if any(not 0x557F80 <= destination < 0x558CE0 for destination in targets):
            raise ValueError(f"{pc:#x}: switch target outside the window handler")
        switches[pc] = tuple(sorted(set(targets)))
    return switches
