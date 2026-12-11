"""Put a donor clip's Bink audio inside a target SoundWave asset, keeping the target's names.

Usage: python graft_voice.py <target base> <donor base> <out base>
  (bases are asset paths without extension; .uasset/.uexp/.ubulk are read/written)

Layout of this game's cooked BINKA SoundWave (UE 5.3), found by comparing assets:
  .uasset  two adjacent u64     = bulk data size (SerialSize / RawSize); at 979/987 for Quest_Voice/<Q>/ assets,
                                  later for deeper paths, so it is searched for
  .uexp    u32 SampleRate at 14, f32 Duration at 22, f32 TotalSamples at 26;
           28-byte UEBA header at the 'ABEU' tag (0x4A); u32 at 118 and 122 = bulk size
  .ubulk   the audio (SEEK chunk + Bink frames)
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
    # target must be a game asset (header at 0x4A); the donor may come from our UE 5.3 encoder
    # project, whose cooked .uexp can lay out the properties differently
    assert tk == 0x4A, "unexpected UEBA header position in target"
    assert dk >= 0, "donor has no UEBA header (not Bink Audio?)"
    assert d_bulk[:4] == b"SEEK", "donor .ubulk is not a SEEK-chunk Bink stream"
    # SoundWave properties (unversioned): f32 Duration at 22, f32 TotalSamples at 26 — the game
    # reports these, so they must describe the new audio, not the target's original clip.
    t_rate, t_n = struct.unpack_from("<II", t_exp, tk + 8)
    d_rate, d_n = struct.unpack_from("<II", d_exp, dk + 8)
    assert abs(struct.unpack_from("<f", t_exp, 22)[0] - t_n / t_rate) < 1e-3, "Duration not at 22"
    assert abs(struct.unpack_from("<f", t_exp, 26)[0] - t_n) < 1, "TotalSamples not at 26"
    assert d_rate == t_rate == struct.unpack_from("<I", t_exp, 14)[0], "sample rate mismatch"
    struct.pack_into("<ff", t_exp, 22, d_n / d_rate, float(d_n))
    t_exp[tk:tk + 28] = d_exp[dk:dk + 28]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out + ".uasset", "wb").write(t_asset)
    open(out + ".uexp", "wb").write(t_exp)
    open(out + ".ubulk", "wb").write(d_bulk)

if __name__ == "__main__":
    graft(*sys.argv[1:4])
