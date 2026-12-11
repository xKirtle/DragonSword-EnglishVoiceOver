# Usage: python binka_to_ueba.py <asset path without extension> <out.ueba> J   (then: vgmstream-cli -o out.wav out.ueba)
# UE 5.3 BINKA SoundWave -> standalone UEBA: 28-byte header from .uexp with seek table re-inlined from the .ubulk SEEK chunk.
import sys,struct
mode=sys.argv[3]
u=open(sys.argv[1]+".uexp","rb").read(); k=u.find(b"ABEU"); h=u[k:k+28]; b=open(sys.argv[1]+".ubulk","rb").read()
cnt=struct.unpack_from(">I",b,8)[0]; f=b.find(b"\x99\x99")
tag,ver,ch,pad,rate,samples,maxc,flags,res=struct.unpack_from("<4sBBHIIHHI",h,0)
if mode=="H": tbl=b[17:f]; n=len(tbl)//2; bpe=1; fl=0
if mode=="I": tbl=b[15:f]; n=len(tbl)//2; bpe=1; fl=0
if mode=="J": tbl=b[17:f]; n=len(tbl)//2; bpe=1; fl=flags
hdr=struct.pack("<4sBBHIIHHIHH",tag,ver,ch,pad,rate,samples,maxc,fl,res,n,bpe)
open(sys.argv[2],"wb").write(hdr+tbl+b[f:])
