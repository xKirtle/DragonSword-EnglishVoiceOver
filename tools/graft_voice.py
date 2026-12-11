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
    assert d_bulk[:4] == b"SEEK", "donor .ubulk is not a SEEK-chunk Bink stream"
    t_rate, t_n = struct.unpack_from("<II", t_exp, tk + 8)
    d_rate, d_n = struct.unpack_from("<II", d_exp, dk + 8)
    def find(fmt, ok):
        hits = [i for i in range(0, tk - 3) if ok(struct.unpack_from(fmt, t_exp, i)[0])]
        assert len(hits) == 1, f"{fmt} property found {len(hits)} times"
        return hits[0]
    o_dur = find("<f", lambda v: abs(v - t_n / t_rate) < 1e-3)
    o_tot = find("<f", lambda v: abs(v - t_n) < 1)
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

if __name__ == "__main__":
    graft(*sys.argv[1:4])
