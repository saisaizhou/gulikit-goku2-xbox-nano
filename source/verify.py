"""Offline verification only. Reads two fixed NS36 images. No USB or Bluetooth I/O.
Python 3.9+, unicorn 2.1.4. See README for test scope and input provenance.
"""
from pathlib import Path
from struct import pack, unpack, unpack_from
from hashlib import sha256
from zipfile import ZipFile
import argparse, random, re
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC, UC_HOOK_CODE, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3

BASE = '93002df365db6ebc76382658cf8c3a557ef9d1eabba60565dcc077d2a6f0df81'
TEST = 'caac9e355dac2ec51c08793b626df6c829030ace20b2c5ce21edd165b921b896'
def checked(path, digest):
    data = Path(path).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Unexpected file: "+str(path))
    return data

def captures(directory):
    # No device identifiers or bonding information retained. Extract only input reports.
    log = checked(directory/'xpadneo-buttons3.log','34bfa936c16a94234a144f49bf9ac2b3db492b0052827a5de4e0f9f4b40be892')
    frames = [bytes.fromhex(x.decode()) for x in re.findall(rb'hid-report: 00000000: (.*)',log)]
    assert len(frames)==731 and all(len(p)==16 and p[0]==1 for p in frames)
    yield 'xpadneo HID (ID removed, 0x25 assumed)',[p[1:] for p in frames]
    z = directory/'nano-button.zip'
    checked(z,'2431829929681045fdf6b5678f3f1355509d5edadf280ac050773630e9b8e238')
    with ZipFile(z) as f:
        raw=f.read('nano-button.btsnoop')
    assert raw[:8]==b'btsnoop\x00' and unpack_from('>I',raw,12)[0]==2001
    i=16
    frames=[]
    while i<len(raw):
        n, flags=unpack_from('>II',raw,i+4)
        rec=raw[i+24:i+24+n]
        i+=24+n
        if (flags&65535)==5 and n==26 and rec[4:11]==bytes.fromhex('12 00 04 00 1b 25 00'):
            frames.append(rec[11:])
    assert len(frames)==54
    yield 'xpadneo ATT 0x25',frames
    log=checked(directory/'nano-619.log','372eb41775bb144ed5800bdc8c7eff4b605b3d6b42232899041a2f19382a2243')
    frames=[bytes.fromhex(x.decode()) for x in re.findall(rb'Handle: 0x0025 Type: Report \(0x2a4d\)\s+Data\[15\]:\s+([0-9a-f ]{44})',log)]
    assert len(frames)==20 and all(len(x)==15 for x in frames)
    yield 'SteamOS #3058 ATT 0x25',frames

R0,R1,R2,R3,SP,LR,PC=UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
F=0x10000000
RAM=0x20000000
STATE=RAM+0xda68
USB=RAM+0xd890
EVENT,LINK,TABLE,DEV,DATA= [RAM+0x10000+j*0x100 for j in range(5)]
END=F+0x1000
class Replay:
    def __init__(self, image):
        u=self.u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        u.mem_map(F,0x30000,UC_PROT_READ|UC_PROT_EXEC)
        u.mem_write(F+0x3000,image)
        u.mem_map(RAM,0x20000,UC_PROT_READ|UC_PROT_WRITE|UC_PROT_EXEC)
        def scatter(uc,address,size,user):
            src,dst,count=[uc.reg_read(r) for r in (R0,R1,R2)]
            assert RAM<=dst<=dst+count<=RAM+0x10000
            dat=bytes(uc.mem_read(src,count)) if address==0x114c8 else bytes(count)
            uc.mem_write(dst,dat)
            uc.reg_write(PC,uc.reg_read(LR))
        u.mem_map(0x11000,0x1000,UC_PROT_READ|UC_PROT_EXEC)
        for target in (0x114c8,0x114d8):
            u.hook_add(UC_HOOK_CODE,scatter,begin=target,end=target)
        self.call(0x41e4,end=F+0x4296,limit=200000)
        self.boot=bytes(u.mem_read(RAM,0x10000))
        u.mem_write(RAM+0xd818,pack('<I',LINK))
        u.mem_write(LINK,pack('<I12xI',0x1234,TABLE))
        u.mem_write(RAM+0xcf94,pack('<I',DEV))
        u.mem_write(DEV+8,pack('<I',LINK))
        u.mem_write(DEV+0x29,b'\x01')
        u.mem_write(DATA,b'Xbox Wireless Controller\0')
        kind=self.call(0xf7ec,DATA,1)
        assert kind==9
        u.mem_write(DEV+12,pack('<I',kind))
        self.call(0x10588,DEV)
        assert bytes(u.mem_read(DEV+0x22,4))==bytes.fromhex('5e04130b')
        u.mem_write(USB+0xc,pack('<II',9,1)) # Switch Pro ready, paired Xbox BLE
        u.mem_write(USB+0x29,b'\x01')
        u.mem_write(USB+0x6e,b'\x00')
        # Use the stock settings template. No persistent user remapping or turbo.
        u.mem_write(RAM+0xdb48,bytes(u.mem_read(F+0x1cb58,28)))
        self.clock=1000
        for entry in [0x43be,0x43b4,0x43d2,0x43dc,0x451c,0x12cfc,0x12b98,0x43aa,0x438c,0x4418,0x4422,0x442c,0x4436,0x4512,0x4558]:
            u.hook_add(UC_HOOK_CODE,self.external,begin=F+entry,end=F+entry)
        u.hook_add(UC_HOOK_MEM_READ,self.read_data,begin=DATA,end=DATA+63)
    def call(self,start,*args,end=END,limit=10000):
        u=self.u
        u.reg_write(SP,RAM+0x1ffe0)
        u.reg_write(LR,END|1)
        for reg,value in zip([R0,R1,R2,R3],args):
            u.reg_write(reg,value)
        try:
            u.emu_start((F+start)|1,end,count=limit)
        except Exception:
            print('PC/LR:',hex(u.reg_read(PC)),hex(u.reg_read(LR)))
            raise
        assert u.reg_read(PC)==end,hex(u.reg_read(PC))
        if end==END: assert u.reg_read(SP)==RAM+0x1ffe0
        return u.reg_read(R0)
    def read_data(self,u,access,addr,size,value,context):
        if addr+size>DATA+self.n:
            self.over.append((u.reg_read(PC),addr-DATA,size))
    def external(self,u,addr,size,context):
        off=addr-F
        a,b,c=[u.reg_read(r) for r in (R0,R1,R2)]
        if off==0x12b98:
            self.states.append(bytes(u.mem_read(a,24)))
            return # execute stock input pipeline, including button translation
        if off==0x12cfc:
            assert b==64
            self.packets.append(bytes(u.mem_read(a,b)))
            u.reg_write(R0,1)
        elif off==0x43aa:
            n,dst=self.alloc.pop(0)
            assert a==n
            u.reg_write(R0,dst)
        elif off==0x4422:
            self.queued.append((b,c))
        elif off==0x43be: self.freed.append(a)
        elif off in (0x43b4,0x438c):
            assert c<=256
            u.mem_write(a,bytes(u.mem_read(b,c)))
        elif off in (0x43d2,0x43dc):
            assert b<=256
            u.mem_write(a,bytes(b))
        elif off==0x451c: u.reg_write(R0,self.clock)
        elif off in (0x4512,0x4558): u.reg_write(R0,0) # timers
        u.reg_write(PC,u.reg_read(LR))
    def discovery(self):
        # Emulate only local Report Reference processing after service discovery.
        u=self.u
        tmp=RAM+0x10900
        u.mem_write(LINK+24,pack('<I',tmp))
        u.mem_write(tmp+4,pack('<H2xI',0x2a4d,tmp+32))
        u.mem_write(TABLE+62,bytes(2))
        entries=[(1,1,0x25),(5,1,0x29),(14,1,0x2d),(3,2,0x31)]
        for i,(rid,rt,h) in enumerate(entries):
            # Discovered value handles and CCCDs are inputs to the test.
            u.mem_write(tmp+36,pack('<H',h))
            u.mem_write(TABLE+18+6*i,pack('<H',h+1 if rt==1 else 0))
            u.mem_write(tmp+64,pack('<HHH2xI',h+(2 if rt==1 else 1),0,2,tmp+96))
            u.mem_write(tmp+96,bytes([rid,rt]))
            self.call(0x17afc,0x1234,tmp+64)
            assert bytes(u.mem_read(TABLE+14+6*i,4))==pack('<BBH',rid,rt,h)
        assert unpack('<H',u.mem_read(TABLE+62,2))[0]==4
        u.mem_write(LINK+24,bytes(4))
    def run(self,payload,h=0x25,ref=(1,1),tail=0,table=None):
        u=self.u
        self.states,self.packets,self.freed,self.over=[],[],[],[]
        self.clock+=50
        self.n=len(payload)
        if table is None and h==0x25 and ref==(1,1):
            self.discovery()
        else:
            if table is None: table=[(*ref,h)]
            assert len(table)<=8
            for i,(rid,rt,handle) in enumerate(table):
                u.mem_write(TABLE+14+i*6,pack('<BBHH',rid,rt,handle,handle+1))
            u.mem_write(TABLE+62,pack('<H',len(table)))
        self.alloc=[(12,EVENT),(self.n,DATA)]
        self.queued=[]
        u.mem_write(RAM+0x10600,pack('<IHHI',0x1234,h,self.n,RAM+0x10700))
        u.mem_write(RAM+0x10700,payload)
        u.mem_write(DATA,bytes([tail])*96)
        self.call(0x178b0,0x17,RAM+0x10600)
        assert not self.alloc and self.queued==[(F+0x1784f,EVENT)]
        assert bytes(u.mem_read(DATA,self.n))==payload
        self.call(0x1784e,0,EVENT)
        assert self.freed==[DATA,EVENT]
        if not self.states:
            assert not self.packets
            return None
        assert len(self.states)==len(self.packets)==1
        return self.states[0],self.packets[0]

def expected(p):
    # Independent decoder. Buttons by physical position, as in the original NS36 table.
    x,y,u,v,lt,rt,d,keys=unpack('<6HBH',p[:15])
    if len(p)>=16: keys|=(p[15]&1)<<16
    if len(p)==19: keys|=(p[18]&15)<<24
    def inv(t):
        if t==0: return 32767
        if t==65535: return -32768
        return 32768-t
    dirs=(0,1,9,8,10,2,6,4,5)
    mask=keys|((dirs[d] if d<=8 else 0)<<20)
    def trig(t): return min(t,1023)*32767//1023
    lx,ly,rx,ry=x-32768,inv(y),u-32768,inv(v)
    state=(9,mask,lx,ly,rx,ry,trig(lt),trig(rt))
    btn=bytearray(3)
    for src,byte,bit in [(0,0,2),(1,0,3),(3,0,0),(4,0,1),(6,2,6),(7,0,6),
                           (10,1,0),(11,1,1),(12,1,4),(13,1,3),(14,1,2),(16,1,5),
                           (20,2,1),(21,2,0),(22,2,3),(23,2,2)]:
        if mask&(1<<src): btn[byte]|=1<<bit
    if lt: btn[2]|=128
    if rt: btn[0]|=128
    def stick(a,b):
        a,b=(a+32768)>>4,(b+32768)>>4
        if abs(a-2048)<300 and abs(b-2048)<300: a=b=2048
        return (a+(b<<12)).to_bytes(3,'little')
    return state,bytes(btn)+stick(lx,ly)+stick(rx,ry)

def check(g,p,h=0x25,tail=0,table=None):
    got=g.run(p,h,tail=tail,table=table)
    assert got is not None and not g.over,(p.hex(),g.over)
    s,r=got
    assert len(r)==64 and r[0]==0x30
    a=unpack('<I4xI4h2H',s)
    e,o=expected(p)
    assert a==e,(p.hex(),a,e)
    assert r[3:12]==o,(p.hex(),r[3:12].hex(),o.hex())
    return r[:1]+r[2:]

def sample(x=32768,y=32768,u=32768,v=32768,lt=0,rt=0,d=0,k=0):
    return pack('<6HBH',x,y,u,v,lt,rt,d,k)

def main():
    if not __debug__: raise SystemExit('Do not run tests with -O')
    ap=argparse.ArgumentParser()
    ap.add_argument('stock_bin')
    ap.add_argument('modified_bin')
    ap.add_argument('--captures',type=Path)
    args=ap.parse_args()
    a=checked(args.stock_bin,BASE)
    b=checked(args.modified_bin,TEST)
    diff=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y]
    assert len(a)==len(b)==0x21000 and len(diff)==70
    assert all(0x14860<=i<0x1489e or 0x1863a<=i<0x18646 for i in diff)
    print('Image validation: OK, 70 bytes differ in 2 code windows. Header and secondary image identical.')
    stock,mod=Replay(a),Replay(b)
    assert stock.boot==mod.boot
    print('Startup memory at C entry: identical; name mapping Xbox Wireless Controller -> type 9 on both.')
    if args.captures:
        for name,stream in captures(args.captures):
            for p in stream:
                assert stock.run(p) is None
                assert check(mod,p,tail=0)==check(mod,p,tail=1)
            print('%s: %d frames; stock 0 forwarded, mod all matched (two guard patterns).'%(name,len(stream)))
    # The check below uses a synthetic old handle to isolate the Share-byte issue.
    p=sample(k=1)
    assert stock.run(p,0x1e,tail=1)[1][4]&0x20 and stock.over==[(0x1001b63a,15,1)]
    assert check(mod,p,0x1e,tail=0)==check(mod,p,0x1e,tail=1)
    print('15-byte read boundary and false Capture: fixed.')
    n=0
    for i in range(8):
        t=[(5,1,0x120+j) for j in range(8)]
        t[i]=(1,1,0x25)
        check(mod,p,table=t)
    print('Discovery table: 8/8 positions passed.')
    for h in (0x1e,0x30,0x36,0x25):
        for length in range(15):
            assert mod.run(p[:length],h) is None and not mod.over
            n+=1
    for l in (16,17,18,19,20,31,64):
        assert mod.run(bytes(l)) is None
        n+=1
    for h,ref in [(0x25,(5,1)),(0x25,(14,1)),(0x25,(1,2)),(0x25,(1,3)),(0x25,(0,129)),(0x29,(5,1)),(0x2d,(14,1)),(0x31,(3,2)),(0x26,(1,1)),(0x125,(1,1))]:
        assert mod.run(p,h,ref) is None
        n+=1
    for table in [[],[(1,1,0x1e)],[(1,1,0x125)]]:
        assert mod.run(p,table=table) is None
        n+=1
    print('Rejected unexpected length / handle / reference / missing discovery entry:',n)
    rng=random.Random(368)
    samples=[sample(k=1<<bit) for bit in (0,1,3,4,6,7,10,11,12,13,14)]
    samples+=[sample(d=d) for d in range(256)]
    samples+=[sample(lt=i,rt=1023-i) for i in range(1024)]
    samples+=[sample(i,j,j,i) for i in (0,1,32767,32768,65534,65535) for j in (0,1,32767,32768,65534,65535)]
    samples+=[sample(*(rng.randrange(65536) for j in range(4)),rng.randrange(1024),rng.randrange(1024),
                     rng.randrange(9),rng.getrandbits(16)&0x7cdb) for i in range(512)]
    for p in samples: check(mod,p,tail=0xff)
    print('Synthetic Nano cases (including all trigger levels and all hat bytes):',len(samples))
    n=0
    for h in (0x1e,0x30,0x36):
        for extra in (b'\x00',b'\x01',b'\x00\x00\x00\x0f',b'\x01\x00\x00\x05'):
            for p in samples[:11]+samples[-64:]:
                q=p+extra
                assert check(mod,q,h)==check(stock,q,h)
                n+=1
    print('Original 16/19-byte paths (3 handles, Share off/on, including paddles):',n,'stock-equivalent')
    print('PASS. Emulated input -> Switch Pro report before USB. No device or live BLE traffic.')
if __name__=='__main__': main()
