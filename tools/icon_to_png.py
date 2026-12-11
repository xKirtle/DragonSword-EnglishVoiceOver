"""Convert this game's uncompressed (PF_B8G8R8A8) UI textures to PNG.

  python icon_to_png.py <out dir> <asset base> [<asset base> ...]     (base = path without .uasset/.uexp)
The mip-0 pixels sit inline in the .uexp right after a bulk-data header; the mip's SizeX/SizeY follow them.
"""
import os, struct, sys, zlib


def png(path, w, h, rgba):
    raw = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def convert(base, out_dir):
    u = open(base + ".uexp", "rb").read()
    k = u.find(b"PF_B8G8R8A8")
    assert k > 0, "not an uncompressed BGRA texture"
    w, h = struct.unpack_from("<II", u, k - 16)          # SizeX, SizeY, (packed), FString length, then the format name
    n = w * h * 4
    # the pixels are followed by the mip's SizeX, SizeY, SizeZ (=1): find that footer
    foot = struct.pack("<III", w, h, 1)
    end = u.find(foot, k)
    while end != -1 and end - n < k:
        end = u.find(foot, end + 1)
    assert end != -1, "mip footer not found"
    bgra = u[end - n:end]
    rgba = bytearray(bgra)
    rgba[0::4], rgba[2::4] = bgra[2::4], bgra[0::4]
    dst = os.path.join(out_dir, os.path.basename(base) + ".png")
    png(dst, w, h, bytes(rgba))
    return dst, w, h


if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    for b in sys.argv[2:]:
        try:
            print("%s  %dx%d" % convert(b, sys.argv[1]))
        except AssertionError as e:
            print(f"skip {os.path.basename(b)}: {e}")
