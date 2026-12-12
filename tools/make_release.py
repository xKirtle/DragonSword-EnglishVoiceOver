"""Package the built pak as the release zip, the same file for GitHub Releases and Nexus Mods.

    python -I tools/make_release.py 0.2.0             # build/DragonSword-EnglishVoiceOver-0.2.0.zip
    python -I tools/make_release.py 0.2.0 --upload    # and attach it to GitHub release v0.2.0 (needs gh)

The zip mirrors the game's folders from its install folder (DS/Content/Paks/<pak>), the layout Vortex deploys for
this game and the one a player extracts into the game folder by hand. Build and test the pak first
(run_fast.py, then play it); this only packages it, and checks the copy in the zip is byte for byte the pak.
"""
import argparse, hashlib, os, re, subprocess, sys, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAK = os.path.join(ROOT, "build", "zz_EnglishVO-WindowsClient_P.pak")
INNER = "DS/Content/Paks/" + os.path.basename(PAK)


def sha1(f):
    h = hashlib.sha1()
    while chunk := f.read(1 << 22):
        h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("version", help="release version, e.g. 0.2.0")
    ap.add_argument("--upload", action="store_true", help="attach the zip to GitHub release v<version> (replaces an asset of the same name)")
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        sys.exit(f"version should look like 0.2.0, not {a.version!r}")
    if not os.path.exists(PAK):
        sys.exit(f"no pak at {PAK}: build it first (python -I tools/run_fast.py)")
    out = os.path.join(ROOT, "build", f"DragonSword-EnglishVoiceOver-{a.version}.zip")
    tmp = out + ".part"
    # Bink audio barely compresses; deflate still saves a few percent of the download
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        z.write(PAK, INNER)
    with open(PAK, "rb") as f:
        want = sha1(f)
    with zipfile.ZipFile(tmp) as z:
        names = z.namelist()
        with z.open(INNER) as f:
            got = sha1(f)
    if names != [INNER] or got != want:
        os.remove(tmp)
        sys.exit("the pak in the zip doesn't match the built pak; nothing written")
    os.replace(tmp, out)
    print(f"{os.path.relpath(out, ROOT)}: {INNER}, {os.path.getsize(out) / 1e6:.1f} MB, pak sha1 {want}")
    if a.upload:
        subprocess.run(["gh", "release", "upload", f"v{a.version}", out, "--clobber"], cwd=ROOT, check=True)
        print(f"attached to GitHub release v{a.version}")


if __name__ == "__main__":
    main()
