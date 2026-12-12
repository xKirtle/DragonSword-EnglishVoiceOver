"""Read and retime the game's lip-sync assets (GeppettoDataAsset, Sound/Voice/Quest_Voice/*_KO).

The game plays a dialogue line through its lip-sync asset and the sound stops when the asset's key track ends (the last
key is a PAUSE at about the end of the Korean speech), so an English line longer than the Korean one is cut off.
Each asset ends with an array of mouth-shape keys, serialized as unversioned properties:
    u16 fragment (skip 0, last, 3 values; bit 7 = some values are zero, then a 1-byte mask of the zeroed ones)
    FString name (AA, KK, PAUSE...), f32 weight, f32 time   -- zero values are left out
The array is the last property before the 4-byte package tag."""
import struct

TAG = bytes.fromhex("c1832a9e")


def key_at(e, p):
    """Parse one key at p: (next p, [offset of each float], name, time offset or None) or None if it isn't one."""
    if p + 2 > len(e): return None
    frag = struct.unpack_from("<H", e, p)[0]
    skip, zero, last, n = frag & 0x7F, frag >> 7 & 1, frag >> 8 & 1, frag >> 9
    if skip or not last or not 1 <= n <= 3: return None
    p += 2; mask = 0
    if zero: mask = e[p]; p += 1
    vals = [i for i in range(n) if not mask >> i & 1]
    name, t_off = "", None
    for i in vals:
        if i == 0:   # FString
            if p + 4 > len(e): return None
            ln = struct.unpack_from("<i", e, p)[0]
            if not 2 <= ln <= 12 or p + 4 + ln > len(e) or e[p + 4 + ln - 1] != 0: return None
            s = e[p + 4:p + 4 + ln - 1]
            if not s.isascii() or not s.isalpha(): return None
            name = s.decode(); p += 4 + ln
        else:
            if p + 4 > len(e): return None
            if i == 2: t_off = p
            p += 4
    return p, name, t_off


def keys(e):
    """[(name, time offset)] of the key array; the count (i32) sits just before the first key."""
    end = len(e) - 4
    assert e[end:] == TAG, "no package tag"
    for start in range(4, end):
        cnt = struct.unpack_from("<i", e, start - 4)[0]
        if not 1 <= cnt <= 2000: continue
        p, out = start, []
        while p < end:
            k = key_at(e, p)
            if not k: break
            p = k[0]; out.append(k[1:])
        if out and len(out) == cnt and e[p:end].strip(b"\0") == b"":
            return out
    raise AssertionError("key array not found")


def times(e):
    return [struct.unpack_from("<f", e, o)[0] if o is not None else 0.0 for _, o in keys(e)]


def retime(e, scale):
    """Stretch every key time by scale (the English length / the Korean length)."""
    e = bytearray(e)
    for _, o in keys(e):
        if o is not None: struct.pack_into("<f", e, o, struct.unpack_from("<f", e, o)[0] * scale)
    return bytes(e)


def set_last(e, t):
    """Move the last key (the closing PAUSE) to time t."""
    e = bytearray(e); o = keys(e)[-1][1]
    assert o is not None, "last key has no time"
    struct.pack_into("<f", e, o, t)
    return bytes(e)
