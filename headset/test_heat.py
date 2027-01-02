# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Runs Valve's own backlight and sensor code in an emulator, stock and patched, and compares them.

    python -m pip install unicorn
    python headset/test_heat.py VALVE.fw"""
import ctypes,os,random,struct,sys
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,os.path.join(HERE,'..','tools'))
import patch_headset as P
from unicorn import *; from unicorn.arm_const import *
B=0x412000
if len(sys.argv)!=2: sys.exit(__doc__)
stock,_=P.unpack(open(sys.argv[1],'rb').read())
new=P.patch(stock,open(os.path.join(HERE,'heat.bin'),'rb').read())
R=[UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]; CAL=[UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11]
class M:
    def __init__(s,img):
        s.u=u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS); u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        u.mem_map(0x400000,0x80000); u.mem_write(B,img); u.mem_map(0x20000000,0x30000); u.mem_map(0xE000E000,0x1000)
        u.mem_write(0xE000ED88,struct.pack('<I',0xF<<20))
        s.w=[];s.log=[];s.temp=0;s.err=0;s.bad=[]
        for src,dst,n,f in ((0x441dc0,0x20002000,0x1c8c,0x412144),(0x44252c,0x2001d518,0x74,0x4121a0)):  # Valve's start-up copies
            for x,v in zip(R,(src,dst,n)): u.reg_write(x,v)
            u.reg_write(UC_ARM_REG_SP,0x20027c00); u.reg_write(UC_ARM_REG_LR,0x400001); u.emu_start(f|1,0x400000,count=200000)
        u.hook_add(UC_HOOK_CODE,s.code); u.hook_add(UC_HOOK_MEM_WRITE,s.mw)
        s.b(0x20003a7a,1); s.b(0x20003a78,1); s.b(0x20003a79,2); s.b(0x20003a5f,0); s.b(0x20003a5c,1); s.b(0x20003a5d,1); s.b(0x200038c8,1)
        u.mem_write(0x20003a8c,struct.pack('<f',-1)); u.mem_write(0x20003a90,struct.pack('<I',3)); s.b(0x20003a94,0)
    def b(s,a,v): s.u.mem_write(a,bytes([v]))
    def rb(s,a): return s.u.mem_read(a,1)[0]
    def cs(s,a): return bytes(s.u.mem_read(a,120)).split(b'\0')[0].decode()
    def ret(s,v=0): s.u.reg_write(UC_ARM_REG_R0,v&0xffffffff); s.u.reg_write(UC_ARM_REG_PC,s.u.reg_read(UC_ARM_REG_LR)|1)
    def code(s,u,a,n,_):
        r=[u.reg_read(x) for x in R]
        if a==0x437344:          # the sensor over I2C
            t=int(s.temp*16)&0x1fff; u.mem_write(r[2],struct.pack('>H',t)); s.ret(s.err)
        elif a==0x41c320: s.w.append(('chip',r[0],r[1],r[2])); s.ret()
        elif a==0x436910: s.w.append(('pwm',r[0],r[1],r[2])); s.ret()
        elif a in(0x430ff0,0x43103c): s.w.append(('switch',a==0x430ff0)); s.ret(1)
        elif a==0x41c1e8: s.ret(1)
        elif a==0x41c1bc: s.ret(1)
        elif a==0x43c138: s.ret(1000)
        elif a==0x42a664: s.ret()
        elif a==0x42a64e: s.log.append(s.cs(r[0])%tuple(x if x<1<<31 else x-(1<<32) for x in r[1:1+s.cs(r[0]).count('%')])); s.ret()
    def mw(s,u,t,a,n,v,_):
        if s.ours and not (0x20020000<=a<0x20028000): s.bad.append(hex(a))
    ours=False
    def call(s,f,*a):
        u=s.u; sp=0x20027c00; u.reg_write(UC_ARM_REG_SP,sp)
        for x,v in zip(R,a): u.reg_write(x,v)
        for i,x in enumerate(CAL): u.reg_write(x,0x1110+i)
        u.reg_write(UC_ARM_REG_LR,0x400001); u.emu_start(f|1,0x400000,count=200000)
        assert u.reg_read(UC_ARM_REG_PC)&~1==0x400000,hex(u.reg_read(UC_ARM_REG_PC))
        assert u.reg_read(UC_ARM_REG_SP)==sp and all(u.reg_read(x)==0x1110+i for i,x in enumerate(CAL)),'registers damaged'
        return u.reg_read(UC_ARM_REG_R0)
    def light(s,gain,mode,on=0,dim=None):
        s.u.mem_write(0x20003a80,struct.pack('<f',gain)); s.b(0x20003a7b,mode); s.b(0x20003a88,on)
        s.u.mem_write(0x20003a60,bytes(12))
        if dim is not None: s.b(0x2001c379,dim)
        s.w=[]; r=s.call(0x42fdf0,0); return r,s.w,bytes(s.u.mem_read(0x20003a60,0x20)).hex()+' applied '+bytes(s.u.mem_read(0x20003a84,4)).hex()
TICK=struct.unpack_from('<I',new,len(stock)+12)[0]&~1
a,b=M(stock),M(new); n=0
same=lambda x,y:x[:2]==y[:2] and x[2]==y[2]
for mode in range(0,14):
    for on in(0,1):
        for g in(0,.02,.3,.8,1,1.11,1.2,1.6,2.0):
            assert same(a.light(g,mode,on),b.light(g,mode,on,0)),(mode,g); n+=1
            for dim in(1,13,40):
                f=ctypes.c_float; eq=f(f(f(g).value*(100-dim)).value*f(.01).value).value
                x,y=a.light(eq,mode,on),b.light(g,mode,on,dim); assert same(x,y),(mode,on,g,dim,x,y); n+=1
print('brightness: %d cases, same as Valve at the lowered setting'%n)
def tick(t,err=0):
    b.temp,b.err=t,err; b.b(0x2001c371,0); b.ours=True; b.call(TICK,0x2001c384); b.ours=False; return b.rb(0x2001c379),b.rb(0x2001c371)
b.b(0x2001c379,0); b.bad=[]; b.log=[]
for _ in range(50): assert tick(64.9)==(0,0)
d=[tick(72.5) for _ in range(60)]; assert d[0]==(1,1) and d[-1]==(20,0),d; print('72.5 C: settles at',d[-1][0],'% less after',5*[x[0] for x in d].index(20)+5,'s')
d=[tick(99) for _ in range(60)]; assert max(x[0] for x in d)==40; print('99 C: most',d[-1][0],'%')
d=[tick(78.5) for _ in range(20)]; assert d[-1][0]==40; d=[tick(75) for _ in range(60)]; print('cooling to 75 C holds at',d[-1][0],'%')
random.seed(1)
v=[tick(75+random.uniform(-.9,.9))[0] for _ in range(300)]; ch=sum(x!=y for x,y in zip(v,v[1:])); print('noise of 0.9 C: %d changes in 25 min'%ch)
for e,t in((1,80),(0,200),(0,0),(0,-10)):
    b.b(0x2001c379,20); d=[tick(t,e)[0] for _ in range(30)]; assert d[-1]==0,(e,t,d); 
print('failed sensor or nonsense: back to full brightness in',5*d.index(0)+5,'s')
b.b(0x2001c379,20); [tick(40) for _ in range(30)]; assert b.rb(0x2001c379)==0
b.b(0x20003a7a,0); assert tick(90)==(1,0); b.b(0x20003a7a,1); print('screens off: no backlight update')
b.b(0x2001c379,255); assert tick(50)[0]<255; 
print('log:',b.log[:2]); print('memory it writes outside the stack:',sorted(set(b.bad)))
print('all passed')
