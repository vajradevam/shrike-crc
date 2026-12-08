#!/usr/bin/env python3
"""Write sim/vectors.txt: 'len b0 b1 ... expected_crc' per line. Expected values come from zlib,
and the well-known published check values are asserted so we don't just trust zlib blindly."""
import zlib, random, os
KNOWN = {  # published CRC-32 check values
    b"": 0x00000000, b"a": 0xE8B7BE43, b"abc": 0x352441C2, b"123456789": 0xCBF43926,
    b"The quick brown fox jumps over the lazy dog": 0x414FA339,
    bytes(32): 0x190A55AD, b"\xff" * 32: 0xFF6CAB0B, bytes(range(32)): 0x91267E8A,
}
for m, c in KNOWN.items():
    assert zlib.crc32(m) == c, (m, hex(zlib.crc32(m)))
random.seed(1)
msgs = list(KNOWN) + [bytes(random.randrange(256) for _ in range(n)) for n in (1,2,3,4,5,7,8,9,15,16,17,63,64,65,255,256,1000)]
with open(os.path.join(os.path.dirname(__file__), "vectors.txt"), "w") as f:
    for m in msgs:
        f.write(" ".join([str(len(m))] + [f"{b:x}" for b in m] + [f"{zlib.crc32(m):x}"]) + "\n")
print(len(msgs), "vectors")
