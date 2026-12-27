import struct,bisect
import os; P=os.environ.get('WOH_MAC') or os.path.join(os.path.dirname(os.path.abspath(__file__)),'../../asset_swap/woh 1.2/wohgame.app/Contents/MacOS/wohgame')
D=open(P,'rb').read(); U=lambda o:struct.unpack_from('<I',D,o)[0]; Q=lambda o:struct.unpack_from('<Q',D,o)[0]
assert U(0)==0xfeedfacf
segs=[];secs=[];o=32
for _ in range(U(16)):
    c,n=U(o),U(o+4)
    if c==0x19:
        segs.append((D[o+8:o+24].rstrip(b'\0').decode(),Q(o+24),Q(o+32),Q(o+40),Q(o+48)))
        for i in range(U(o+64)):
            s=o+72+80*i; secs.append((D[s:s+16].rstrip(b'\0').decode(),D[s+16:s+32].rstrip(b'\0').decode(),Q(s+32),Q(s+40),U(s+48),U(s+64),U(s+68),U(s+72)))
    if c==2: symoff,nsym,stroff,strsz=U(o+8),U(o+12),U(o+16),U(o+20)
    if c==0xb: indoff,nind=U(o+56),U(o+60)
    if c in(0x80000034,0x80000033,0x80000022,0x22): fix=(c,U(o+8),U(o+12))
    o+=n
S=[]
names=[]
for i in range(nsym):
    x,t,sec,desc,val=struct.unpack_from('<IBBHQ',D,symoff+16*i); e=D.index(b'\0',stroff+x); nm=D[stroff+x:e].decode('latin1'); names.append(nm)
    if t&0xe==0xe and not t&0xe0: S.append((val,nm))
S.sort(); A=[a for a,_ in S]
stubs={}
for sg in secs:
    if sg[5]&0xff==8:
        for k in range(sg[3]//sg[7]): stubs[sg[2]+k*sg[7]]=names[U(indoff+4*(sg[6]+k))]
def sym(a):
    i=bisect.bisect_right(A,a)-1; return S[i] if i>=0 else (0,'?')
def off(a):
    for n,v,vs,fo,fs in segs:
        if v<=a<v+fs: return a-v+fo
text=[s for s in secs if s[0]=='__text'][0]
G=[(a,n) for a,n in S if n.startswith('_gml_') or n.startswith('__Z') and 'gml_' in n and text[2]<=a<text[2]+text[3]]
def end(a): 
    i=bisect.bisect_right(A,a); return A[i] if i<len(A) else text[2]+text[3]
