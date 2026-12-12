"""Write a pak in DragonSword Awakening's customized UE 5.3 format (footer version 101).

Usage: python pakwriter.py <input root> <out.pak>
  <input root> mirrors the game layout under DS/Content, e.g.
  <root>/Sound/Voice/Quest_Voice/C1_MQ001/Dialog_voc_1000101_030_Lute.uasset

Format, as reverse-engineered from the shipped paks:
  * entries stored uncompressed and unencrypted (the game ships such entries too)
  * index = primary + path-hash index + full directory index, each:
      plaintext -> every FString's bytes XOR (popcount(len) ^ 1)
                -> encoded-entries block XOR (popcount(size) ^ 1)
                -> whole buffer XOR 0x1D -> pad by repeating the start -> AES-256-ECB
  * every index hash = SHA1 of that buffer's padded, obfuscated, unencrypted bytes.
    The footer stores the primary hash as-is; the PHI/FDI hashes stored inside the primary
    are XOR'd with popcount(20)^1 = 0x03 like any other byte array (verified on 3 paks;
    the game crashes with "Corrupt pak index" if they're wrong).
"""
import hashlib, json, mmap, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402  (config.local.json)
from ctypes import byref, c_ulong, c_void_p, c_wchar_p, create_string_buffer, windll

KEY = config.aes_key()
MOUNT = "../../../DS/Content/"
GLOBAL_XOR = 0x1D
VERSION = 101


def aes_ecb_encrypt(data: bytes) -> bytes:
    bc = windll.bcrypt
    alg = c_void_p(); bc.BCryptOpenAlgorithmProvider(byref(alg), c_wchar_p("AES"), None, 0)
    mode = "ChainingModeECB"
    bc.BCryptSetProperty(alg, c_wchar_p("ChainingMode"), c_wchar_p(mode), (len(mode) + 1) * 2, 0)
    key = c_void_p(); bc.BCryptGenerateSymmetricKey(alg, byref(key), None, 0, KEY, len(KEY), 0)
    out = create_string_buffer(len(data)); n = c_ulong()
    rc = bc.BCryptEncrypt(key, data, len(data), None, None, 0, out, len(data), byref(n), 0)
    if rc != 0: raise RuntimeError(f"BCryptEncrypt failed {rc:#x}")
    return out.raw


def pk(n: int) -> int:
    return bin(n).count("1") ^ 1


def fstring(s: str) -> bytes:
    raw = s.encode("latin-1") + b"\0"
    return struct.pack("<i", len(raw)) + bytes(c ^ pk(len(raw)) for c in raw)


def seal(plain: bytes):
    """Obfuscate, pad and encrypt an index buffer. Returns (encrypted, sha1)."""
    pre = bytes(c ^ GLOBAL_XOR for c in plain)
    pad = (-len(pre)) % 16
    pre += (pre * 2)[:pad]
    return aes_ecb_encrypt(pre), hashlib.sha1(pre).digest()


def fnv64_path(rel: str, seed: int) -> int:
    h = (0xCBF29CE484222325 + seed) & 0xFFFFFFFFFFFFFFFF
    for c in rel.lower().encode("utf-16-le"):
        h = ((h ^ c) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


ALIASES = "_pakaliases.txt"


def main(root: str, out: str):
    # Incremental: <out>.json records each file's size, mtime and place in the last pak, so an unchanged file is
    # copied out of that pak (one sequential read) instead of opened again: opening 69k freshly written files is
    # most of a pack's time. Any change in size or mtime (every graft rewrites its files) reads the file itself.
    manifest = out + ".json"
    prev = json.load(open(manifest)) if os.path.exists(manifest) and os.path.exists(out) else {}
    old = open(out, "rb") if prev else None
    old_map = mmap.mmap(old.fileno(), 0, access=mmap.ACCESS_READ) if old else None
    files, stamp, reused = [], {}, 0
    for dp, _, fns in os.walk(root):
        for fn in sorted(fns):
            path = os.path.join(dp, fn)
            rel = os.path.relpath(path, root).replace("\\", "/")
            if rel == ALIASES:
                continue
            st = os.stat(path); stamp[rel] = [st.st_size, st.st_mtime_ns]
            pv = prev.get(rel)
            if pv and pv[:2] == stamp[rel]:
                data = old_map[pv[2]:pv[2] + pv[0]]; reused += 1
            else:
                data = open(path, "rb").read()
            files.append((rel, data))
    # extra pak paths a disk folder cannot express, e.g. the game's data tables live under
    # "Design/GameData//" (doubled slash): <root>/_pakaliases.txt lines "disk path<TAB>pak path"
    alias_file = os.path.join(root, ALIASES)
    if os.path.exists(alias_file):
        data_of = dict(files)
        for line in open(alias_file, encoding="utf-8").read().splitlines():
            if line.strip():
                src, dst = line.split("\t")
                files.append((dst, data_of[src]))   # copied: the file stays at its own path too
    files.sort()
    seed = 0x5EED1234
    body = bytearray(); encoded = bytearray(); locs = {}
    for rel, data in files:
        off = len(body)
        # serialized FPakEntry header in front of the data (uncompressed, unencrypted)
        hdr = struct.pack("<qqqi", 0, len(data), len(data), 0) + hashlib.sha1(data).digest() + struct.pack("<BI", 0, 0)
        body += hdr + data
        if rel in stamp: stamp[rel].append(off + len(hdr))   # where the data sits, for the next pack
        locs[rel] = len(encoded)
        flags = (1 << 31) | (1 << 30) | (1 << 29)  # offset/usize/size fit in 32 bits; method 0; 0 blocks
        encoded += struct.pack("<III", flags, off, len(data))
    enc_block = bytes(c ^ pk(len(encoded)) for c in encoded)

    # directory index: dir (relative to mount, trailing '/', root = '/') -> files
    dirs = {}
    for rel, _ in files:
        d, fn = rel.rsplit("/", 1) if "/" in rel else ("", rel)
        dirs.setdefault((d + "/") if d else "/", []).append((fn, locs[rel]))
    fdi = bytearray(struct.pack("<i", len(dirs)))
    for d, entries in dirs.items():
        fdi += fstring(d) + struct.pack("<i", len(entries))
        for fn, loc in entries: fdi += fstring(fn) + struct.pack("<i", loc)
    phi = bytearray(struct.pack("<i", len(files)))
    for rel, _ in files: phi += struct.pack("<Qi", fnv64_path(rel, seed), locs[rel])
    phi += struct.pack("<i", 0)  # empty pruned directory index, as in the shipped paks

    phi_enc, phi_hash = seal(bytes(phi))
    fdi_enc, fdi_hash = seal(bytes(fdi))

    # primary index size is needed for the sub-index offsets; build it twice
    def primary(phi_off, fdi_off):
        p = bytearray(fstring(MOUNT))
        p += struct.pack("<iQ", len(files), seed)
        # hashes inside the index are byte arrays too, so they get the popcount(len)^1 XOR (= 0x03 for 20 bytes)
        p += struct.pack("<iqq", 1, phi_off, len(phi_enc)) + bytes(c ^ pk(20) for c in phi_hash)
        p += struct.pack("<iqq", 1, fdi_off, len(fdi_enc)) + bytes(c ^ pk(20) for c in fdi_hash)
        p += struct.pack("<i", len(enc_block)) + enc_block + struct.pack("<i", 0)
        return seal(bytes(p))
    idx_off = len(body)
    plen = len(primary(0, 0)[0])
    prim_enc, prim_hash = primary(idx_off + plen, idx_off + plen + len(phi_enc))

    footer = bytes(16) + b"\x01" + struct.pack("<Iiqq", 0x5A6F12E1, VERSION, idx_off, len(prim_enc)) + prim_hash
    footer += bytes(160)  # five compression-method name slots, none used
    if old_map: old_map.close(); old.close()
    with open(out + ".tmp", "wb") as f:
        f.write(body); f.write(prim_enc); f.write(phi_enc); f.write(fdi_enc); f.write(footer)
    os.replace(out + ".tmp", out)
    json.dump({r: v for r, v in stamp.items() if len(v) == 3}, open(manifest, "w"))
    print(f"wrote {out}: {len(files)} files ({reused} unchanged, copied from the last pak), {os.path.getsize(out)} bytes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
