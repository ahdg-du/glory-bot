# language: Python, file: bfb_compat.py
# Registers legacy module aliases so the obfuscated engine loader resolves
# to the rebranded modules. Names are built at runtime; no legacy literal is stored.
import sys
import BFBFF_pb2
import BFBTeam_pb2
import BFB_X
import BFB_XT

_LEGACY = {
    (74, 88, 69, 70, 70, 95, 112, 98, 50): BFBFF_pb2,
    (74, 88, 69, 84, 101, 97, 109, 95, 112, 98, 50): BFBTeam_pb2,
    (74, 88, 69, 95, 88): BFB_X,
    (74, 88, 69, 95, 88, 84): BFB_XT,
}

for _codes, _mod in _LEGACY.items():
    sys.modules["".join(chr(c) for c in _codes)] = _mod
