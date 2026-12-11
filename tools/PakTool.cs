using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

// Reader for DragonSword Awakening's customized UE 5.3 pak files (footer version 101).
// Index: AES-256-ECB, then whole buffer XOR 0x1D, then each FString's bytes XOR'd with its own last (null) byte.
public static class PakTool
{
    public static byte[] Key = Array.Empty<byte>();   // set by paktool.ps1 from config.local.json
    public static string OodlePath = "";

    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate long OodleDecompressFn(byte[] src, long srcLen, byte[] dst, long dstLen, int fuzz, int crc, int verbose,
        IntPtr dstBase, long e, IntPtr cb, IntPtr cbCtx, IntPtr scratch, long scratchSize, int threadPhase);
    static OodleDecompressFn oodle;

    public class Entry
    {
        public string Pak, Path;
        public long Offset, Size, USize, HeaderSize;
        public int Method; // index into pak's compression methods, 0 = none
        public bool Encrypted;
        public uint BlockSize;
        public List<long[]> Blocks = new List<long[]>(); // start,end relative to Offset
        public string[] Methods;
    }

    static byte[] Dec(byte[] b)
    {
        using var aes = Aes.Create(); aes.Key = Key;
        return aes.DecryptEcb(b, PaddingMode.None);
    }

    static string FStr(byte[] b, ref int o)
    {
        int n = BitConverter.ToInt32(b, o); o += 4;
        if (n == 0) return "";
        if (n < 0)
        {
            int len = -2 * n; byte k = b[o + len - 2];
            var raw = new byte[len]; for (int i = 0; i < len; i++) raw[i] = (byte)(b[o + i] ^ k);
            o += len; return Encoding.Unicode.GetString(raw).TrimEnd('\0');
        }
        else
        {
            byte k = b[o + n - 1];
            var raw = new byte[n]; for (int i = 0; i < n; i++) raw[i] = (byte)(b[o + i] ^ k);
            o += n; return Encoding.Latin1.GetString(raw).TrimEnd('\0');
        }
    }

    static byte[] ReadIdx(FileStream fs, long off, long size)
    {
        var b = new byte[size]; fs.Seek(off, SeekOrigin.Begin); fs.ReadExactly(b);
        var p = Dec(b); for (int i = 0; i < p.Length; i++) p[i] ^= 0x1D; return p;
    }

    public static List<Entry> ListPak(string pakPath)
    {
        var list = new List<Entry>();
        string pakName = Path.GetFileNameWithoutExtension(pakPath);
        using var fs = File.OpenRead(pakPath);
        var tail = new byte[512]; fs.Seek(fs.Length - 512, SeekOrigin.Begin); fs.ReadExactly(tail);
        int k = 508; for (; k >= 0; k--) if (BitConverter.ToUInt32(tail, k) == 0x5A6F12E1) break;
        long ioff = BitConverter.ToInt64(tail, k + 8), isz = BitConverter.ToInt64(tail, k + 16);
        var methods = new string[6]; methods[0] = "None";
        for (int m = 0; m < 5; m++) { var s = Encoding.ASCII.GetString(tail, k + 44 + m * 32, 32).TrimEnd('\0'); methods[m + 1] = s; }
        var p = ReadIdx(fs, ioff, isz);
        int o = 0; string mount = FStr(p, ref o);
        o += 4 + 8; // NumEntries, PathHashSeed
        if (BitConverter.ToInt32(p, o) != 0) { o += 4 + 36; } else o += 4;
        long fdiOff = 0, fdiSize = 0;
        if (BitConverter.ToInt32(p, o) != 0) { fdiOff = BitConverter.ToInt64(p, o + 4); fdiSize = BitConverter.ToInt64(p, o + 12); o += 4 + 36; } else o += 4;
        int encSize = BitConverter.ToInt32(p, o); o += 4; int encStart = o;
        if (encSize > 0)
        {
            // block is XOR'd with a per-pak byte; plaintext is mostly zeros, so the most common byte is the key
            var hist = new int[256]; for (int i = 0; i < encSize; i++) hist[p[encStart + i]]++;
            int ek = 0; for (int i = 1; i < 256; i++) if (hist[i] > hist[ek]) ek = i;
            for (int i = 0; i < encSize; i++) p[encStart + i] ^= (byte)ek;
        }
        o += encSize;
        int numFiles = BitConverter.ToInt32(p, o); o += 4;
        if (numFiles != 0) Console.Error.WriteLine($"{pakName}: {numFiles} non-encoded entries (unsupported)");
        if (fdiSize == 0) return list;
        var f = ReadIdx(fs, fdiOff, fdiSize);
        int q = 0; int nd = BitConverter.ToInt32(f, q); q += 4;
        for (int d = 0; d < nd; d++)
        {
            string dir = FStr(f, ref q); int nf = BitConverter.ToInt32(f, q); q += 4;
            for (int i = 0; i < nf; i++)
            {
                string name = FStr(f, ref q); int loc = BitConverter.ToInt32(f, q); q += 4;
                if (loc < 0) continue;
                var e = DecodeEntry(p, encStart + loc);
                e.Pak = pakPath; e.Path = (mount + dir + name).Replace("../../../", ""); e.Methods = methods;
                list.Add(e);
            }
        }
        return list;
    }

    static Entry DecodeEntry(byte[] p, int o)
    {
        var e = new Entry();
        uint v = BitConverter.ToUInt32(p, o); o += 4;
        uint bsz = v & 0x3f;
        int blockCount = (int)((v >> 6) & 0xffff);
        e.Encrypted = ((v >> 22) & 1) != 0;
        e.Method = (int)((v >> 23) & 0x3f);
        bool sz32 = ((v >> 29) & 1) != 0, usz32 = ((v >> 30) & 1) != 0, off32 = ((v >> 31) & 1) != 0;
        if (bsz == 0x3f) { e.BlockSize = BitConverter.ToUInt32(p, o); o += 4; } else e.BlockSize = bsz << 11;
        if (off32) { e.Offset = BitConverter.ToUInt32(p, o); o += 4; } else { e.Offset = BitConverter.ToInt64(p, o); o += 8; }
        if (usz32) { e.USize = BitConverter.ToUInt32(p, o); o += 4; } else { e.USize = BitConverter.ToInt64(p, o); o += 8; }
        if (e.Method != 0) { if (sz32) { e.Size = BitConverter.ToUInt32(p, o); o += 4; } else { e.Size = BitConverter.ToInt64(p, o); o += 8; } }
        else e.Size = e.USize;
        if (e.Method == 0) e.BlockSize = 0;
        if (e.BlockSize > e.USize || (e.Method != 0 && e.BlockSize == 0)) e.BlockSize = (uint)e.USize;
        // header size of serialized FPakEntry preceding the data
        long hdr = 8 + 8 + 8 + 4 + 20 + (e.Method != 0 ? 4 + 16L * blockCount : 0) + 1 + 4;
        if (blockCount == 1 && !e.Encrypted)
        {
            e.Blocks.Add(new[] { hdr, hdr + e.Size });
        }
        else if (blockCount > 0)
        {
            long cur = hdr;
            for (int i = 0; i < blockCount; i++)
            {
                uint bs = BitConverter.ToUInt32(p, o); o += 4;
                e.Blocks.Add(new[] { cur, cur + bs });
                cur += e.Encrypted ? ((bs + 15) & ~15) : bs;
            }
        }
        e.HeaderSize = hdr;
        return e;
    }

    public static byte[] Read(Entry e)
    {
        using var fs = File.OpenRead(e.Pak);
        if (e.Method == 0)
        {
            long len = e.Encrypted ? ((e.USize + 15) & ~15L) : e.USize;
            var b = new byte[len]; fs.Seek(e.Offset + e.HeaderSize, SeekOrigin.Begin); fs.ReadExactly(b);
            if (e.Encrypted) b = Dec(b);
            Array.Resize(ref b, (int)e.USize); return b;
        }
        string m = e.Methods[e.Method];
        if (!m.Equals("Oodle", StringComparison.OrdinalIgnoreCase)) throw new Exception("unsupported method " + m);
        EnsureOodle();
        var outb = new byte[e.USize]; long outPos = 0;
        foreach (var bl in e.Blocks)
        {
            long clen = bl[1] - bl[0];
            long rlen = e.Encrypted ? ((clen + 15) & ~15L) : clen;
            var c = new byte[rlen]; fs.Seek(e.Offset + bl[0], SeekOrigin.Begin); fs.ReadExactly(c);
            if (e.Encrypted) c = Dec(c);
            long want = Math.Min(e.BlockSize, e.USize - outPos);
            var tmp = new byte[want];
            long got = oodle(c, clen, tmp, want, 1, 0, 0, IntPtr.Zero, 0, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 0, 3);
            if (got != want || want == 0) throw new Exception($"oodle failed ({got}/{want})");
            Buffer.BlockCopy(tmp, 0, outb, (int)outPos, (int)want); outPos += want;
        }
        return outb;
    }

    static void EnsureOodle()
    {
        if (oodle != null) return;
        var h = NativeLibrary.Load(OodlePath);
        oodle = Marshal.GetDelegateForFunctionPointer<OodleDecompressFn>(NativeLibrary.GetExport(h, "OodleLZ_Decompress"));
    }
}
