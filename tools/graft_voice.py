"""Put a donor clip's Bink audio inside a target SoundWave asset, keeping the target's names.

Usage: python graft_voice.py <target base> <donor base> <out base>
  (bases are asset paths without extension; .uasset/.uexp/.ubulk are read/written)

Layout of this game's cooked BINKA SoundWave (UE 5.3), found by comparing assets:
  .uasset  two adjacent u64     = bulk data size (SerialSize / RawSize); at 979/987 for Quest_Voice/<Q>/ assets,
                                  later for deeper paths, so it is searched for
  .uexp    u32 SampleRate, f32 Duration, f32 TotalSamples (usually at 14, 22, 26; later when extra
           properties are present, so found by value); 28-byte UEBA header at the 'ABEU' tag
           (usually 0x4A); a u32 pair after it = bulk size
  .ubulk   the audio (SEEK chunk + Bink frames)
The UEBA header's byte 5 is the channel count; the game asset's properties say the same, so the donor must match
(a mono stream in a stereo SoundWave plays nothing).
Offsets are checked against the target's real bulk size before patching.
"""
import os, struct, sys

def graft(target, donor, out):
    t_asset = bytearray(open(target + ".uasset", "rb").read())
    t_exp = bytearray(open(target + ".uexp", "rb").read())
    t_size = os.path.getsize(target + ".ubulk")
    d_exp = open(donor + ".uexp", "rb").read()
    d_bulk = open(donor + ".ubulk", "rb").read()
    # the .uasset's bulk-size pair moves with the length of the asset's path, so find it
    # (two adjacent equal sizes: SerialSize, RawSize) rather than assuming offset 979
    for buf, fmt, w, near in ((t_asset, "<Q", 8, None), (t_exp, "<I", 4, 118)):
        pat = struct.pack(fmt, t_size) * 2
        hits = [i for i in range(len(buf) - 2 * w + 1) if buf[i:i + 2 * w] == pat]
        if near is not None and near in hits:
            hits = [near]
        assert len(hits) == 1, f"bulk size pair found {len(hits)} times ({fmt})"
        struct.pack_into("<" + fmt[1] * 2, buf, hits[0], len(d_bulk), len(d_bulk))
    tk, dk = t_exp.find(b"ABEU"), d_exp.find(b"ABEU")
    # the UEBA header is usually at 0x4A, but some assets carry extra properties that push it
    # (and the SampleRate/Duration/TotalSamples properties) later; those are found by value
    assert 0x40 <= tk <= 0x80, "unexpected UEBA header position in target"
    assert dk >= 0, "donor has no UEBA header (not Bink Audio?)"
    assert t_exp[tk + 5] == d_exp[dk + 5], f"channels differ (game {t_exp[tk + 5]}, ours {d_exp[dk + 5]}): it would play silent"
    assert d_bulk[:4] == b"SEEK", "donor .ubulk is not a SEEK-chunk Bink stream"
    t_rate, t_n = struct.unpack_from("<II", t_exp, tk + 8)
    d_rate, d_n = struct.unpack_from("<II", d_exp, dk + 8)
    def find(fmt, ok):
        hits = [i for i in range(0, tk - 3) if ok(struct.unpack_from(fmt, t_exp, i)[0])]
        assert len(hits) == 1, f"{fmt} property found {len(hits)} times"
        return hits[0]
    o_tot = find("<f", lambda v: abs(v - t_n) < 1)
    o_dur = o_tot - 4   # Duration sits just before TotalSamples (searching for its value alone can hit another property)
    assert abs(struct.unpack_from("<f", t_exp, o_dur)[0] - t_n / t_rate) < 1e-3, "Duration not before TotalSamples"
    o_rate = find("<I", lambda v: v == t_rate)
    assert o_tot == o_dur + 4, "Duration/TotalSamples not adjacent"
    # SoundWave properties: the game reports these, so they must describe the new audio.
    # A 48 kHz target takes the donor's rate (the UEBA header below carries it too).
    struct.pack_into("<I", t_exp, o_rate, d_rate)
    struct.pack_into("<ff", t_exp, o_dur, d_n / d_rate, float(d_n))
    t_exp[tk:tk + 28] = d_exp[dk:dk + 28]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out + ".uasset", "wb").write(t_asset)
    open(out + ".uexp", "wb").write(t_exp)
    open(out + ".ubulk", "wb").write(d_bulk)


# Streamed (chunked) SoundWaves: the long profile monologues are split into ~256 KB chunks. Layout (UE 5.3, cooked):
#   .uexp   ... u32 NumChunks | chunk 0: u32 0, 0, 1, 0 + the 28-byte UEBA header inline + u32 28, 28 |
#           chunks 1..N-1: u32 3, index, DataSize, AudioDataSize, first audio frame | package tag
#   .uasset ends with the data-resource table: u32 version, u32 count, then per chunk 44 bytes
#           (u32 flags, i64 offset, i64 duplicate offset, i64 size, i64 raw size, i32 outer, u32 legacy flags);
#           chunk 0's offset points into the .uexp (the inline header), the others into the .ubulk
# A graft takes the donor's chunks (its count may differ from the target's), so both files change length and the
# summary's header size, the export's offset and size, and the bulk-data start offset are rewritten to match.
RES = 44


def chunks(exp, asset):
    """(index of NumChunks in the .uexp, chunk count, [(seek frame, size)] of chunks 1.., resource-table start)."""
    k = exp.find(b"ABEU"); nc = k - 20
    n = struct.unpack_from("<I", exp, nc)[0]
    assert struct.unpack_from("<4I", exp, k - 16) == (0, 0, 1, 0), "unexpected chunk 0 header"
    assert struct.unpack_from("<2I", exp, k + 28) == (28, 28), "chunk 0 is not the 28-byte header"
    recs, o = [], k + 36
    for i in range(1, n):
        flag, idx, size, audio, seek = struct.unpack_from("<5I", exp, o); o += 20
        assert (flag, idx) == (3, i) and size == audio, f"unexpected chunk record {i}"
        recs.append((seek, size))
    assert exp[o:] == exp[-4:] and len(exp) - o == 4, "bytes after the chunk table"
    table = len(asset) - RES * n
    assert struct.unpack_from("<I", asset, table - 4)[0] == n, "data-resource table not at the end of the .uasset"
    return nc, n, recs, table


def graft_chunked(target, donor, out):
    t_asset = open(target + ".uasset", "rb").read(); t_exp = bytearray(open(target + ".uexp", "rb").read())
    d_asset = open(donor + ".uasset", "rb").read(); d_exp = open(donor + ".uexp", "rb").read()
    d_bulk = open(donor + ".ubulk", "rb").read()
    tnc, tn, _, ttab = chunks(t_exp, t_asset)
    dnc, dn, drecs, dtab = chunks(d_exp, d_asset)
    assert sum(s for _, s in drecs) == len(d_bulk), "donor .ubulk is not its chunks back to back"
    assert d_bulk[:4] == b"SEEK", "donor .ubulk is not a SEEK-chunk Bink stream"
    tk, dk = t_exp.find(b"ABEU"), d_exp.find(b"ABEU")
    assert t_exp[tk + 5] == d_exp[dk + 5], f"channels differ (game {t_exp[tk + 5]}, ours {d_exp[dk + 5]}): it would play silent"
    # the SoundWave properties before the chunk table describe the new audio (as in graft())
    t_rate, t_n = struct.unpack_from("<II", t_exp, tk + 8)
    d_rate, d_n = struct.unpack_from("<II", d_exp, dk + 8)
    def find(fmt, ok):
        hits = [i for i in range(0, tnc) if ok(struct.unpack_from(fmt, t_exp, i)[0])]
        assert len(hits) == 1, f"{fmt} property found {len(hits)} times"
        return hits[0]
    o_tot = find("<f", lambda v: abs(v - t_n) < 1)
    o_dur = o_tot - 4   # Duration sits just before TotalSamples (searching for its value alone can hit another property)
    assert abs(struct.unpack_from("<f", t_exp, o_dur)[0] - t_n / t_rate) < 1e-3, "Duration not before TotalSamples"
    o_rate = find("<I", lambda v: v == t_rate)
    assert o_tot == o_dur + 4, "Duration/TotalSamples not adjacent"
    struct.pack_into("<I", t_exp, o_rate, d_rate)
    struct.pack_into("<ff", t_exp, o_dur, d_n / d_rate, float(d_n))
    # new .uexp: the target's properties, then the donor's chunk table
    exp = bytes(t_exp[:tnc]) + struct.pack("<I", dn) + struct.pack("<4I", 0, 0, 1, 0) + d_exp[dk:dk + 28] + struct.pack("<2I", 28, 28)
    for i, (seek, size) in enumerate(drecs, 1):
        exp += struct.pack("<5I", 3, i, size, size, seek)
    exp += t_exp[-4:]
    # new .uasset: the target's header, then one data resource per donor chunk (entries copied from the target's)
    e0, e1 = t_asset[ttab:ttab + RES], t_asset[ttab + RES:ttab + 2 * RES]
    table = bytearray(struct.pack("<I", dn))
    ent = bytearray(e0); struct.pack_into("<q", ent, 4, tnc + 20)   # chunk 0 lives in the .uexp, just after its header
    table += ent; off = 0
    for _, size in drecs:
        ent = bytearray(e1); struct.pack_into("<q", ent, 4, off); struct.pack_into("<qq", ent, 20, size, size)
        table += ent; off += size
    asset = bytearray(t_asset[:ttab - 4]) + table
    # lengths recorded in the header: summary TotalHeaderSize (i32 at 28), the export's SerialOffset and
    # SerialSize then SerialOffset (i64, adjacent), BulkDataStartOffset (i64)
    A, E, nA, nE = len(t_asset), len(t_exp), len(asset), len(exp)
    assert struct.unpack_from("<i", asset, 28)[0] == A, "TotalHeaderSize not at 28"
    struct.pack_into("<i", asset, 28, nA)
    def patch(old, new, what, where=None):
        pat = struct.pack("<q", old)
        hits = [i for i in range(0, ttab - 4 - 7) if asset[i:i + 8] == pat and (where is None or where(i))]
        assert len(hits) == 1, f"{what} found {len(hits)} times"
        struct.pack_into("<q", asset, hits[0], new); return hits[0]
    o_size = patch(E - 4, nE - 4, "export SerialSize")
    patch(A, nA, "export SerialOffset", lambda i: i == o_size + 8)
    patch(A + E - 4, nA + nE - 4, "BulkDataStartOffset", lambda i: i < 400)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out + ".uasset", "wb").write(asset)
    open(out + ".uexp", "wb").write(exp)
    open(out + ".ubulk", "wb").write(d_bulk)


def chunk_count(base):
    e = open(base + ".uexp", "rb").read(); return struct.unpack_from("<I", e, e.find(b"ABEU") - 20)[0]


def graft_any(t, d, o):
    """graft() for the usual single-chunk asset, graft_chunked() for streamed ones (or a .ubulk with padding)."""
    if chunk_count(t) == 2 and chunk_count(d) == 2:
        try:
            return graft(t, d, o)
        except AssertionError:
            pass
    graft_chunked(t, d, o)


if __name__ == "__main__":
    graft_any(*sys.argv[1:4])
