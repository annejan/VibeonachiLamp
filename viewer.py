import ctypes, pygame, numpy as np, math
from PIL import Image

SCREEN=800
HOURS_PER_SECOND=2.0   # simulated time speed

# ---------- load C (build with: make lib) ----------
lib=ctypes.CDLL("./lib/led_engine.so")
lib.led_count.restype=ctypes.c_int
lib.led_position.argtypes=[ctypes.c_int,ctypes.POINTER(ctypes.c_float)]
lib.led_sun_position.argtypes=[ctypes.c_int,ctypes.c_float,
                               ctypes.POINTER(ctypes.c_float),ctypes.POINTER(ctypes.c_float)]
NUM_LEDS=lib.led_count()
lib.led_set_textures.argtypes=[ctypes.POINTER(ctypes.c_uint8),ctypes.c_int,ctypes.c_int,
                               ctypes.POINTER(ctypes.c_uint8),ctypes.c_int,ctypes.c_int]
lib.led_render_quat.argtypes=[ctypes.c_float]*6+[ctypes.POINTER(ctypes.c_uint8)]

# ---------- textures ----------
def load_tex(p,size):
    img=Image.open(p).convert("RGB").resize(size)
    a=np.array(img,dtype=np.uint8)
    print(f"{p}: {a.shape[1]}×{a.shape[0]} ({a.size/1024:.1f} KB)")
    return a,a.shape[1],a.shape[0]

day,dw,dh=load_tex("world_day.png",(128,64))
night,nw,nh=load_tex("world_night.png",(64,32))

lib.led_set_textures(
    day.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)), dw, dh,
    night.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)), nw, nh
)


rgb=np.zeros(NUM_LEDS*3,dtype=np.uint8)

# ---------- quaternion helpers ----------
def q_axis(a,ang):
    s=math.sin(ang/2)
    return np.array([math.cos(ang/2),a[0]*s,a[1]*s,a[2]*s],np.float32)

def qmul(a,b):
    return np.array([
        a[0]*b[0]-a[1]*b[1]-a[2]*b[2]-a[3]*b[3],
        a[0]*b[1]+a[1]*b[0]+a[2]*b[3]-a[3]*b[2],
        a[0]*b[2]-a[1]*b[3]+a[2]*b[0]+a[3]*b[1],
        a[0]*b[3]+a[1]*b[2]-a[2]*b[1]+a[3]*b[0]
    ],np.float32)

# ---------- LED positions, straight from the engine ----------
def led_positions(n):
    buf=(ctypes.c_float*3)()
    pts=[]
    for i in range(n):
        lib.led_position(i,buf)
        pts.append(tuple(buf))
    return np.array(pts,np.float32)
pts=led_positions(NUM_LEDS)

pygame.init()
screen=pygame.display.set_mode((SCREEN,SCREEN))
pygame.event.set_grab(True)
pygame.mouse.set_visible(False)
clock=pygame.time.Clock()

q=np.array([1,0,0,0],np.float32)
yday,hours=171,12.0   # June solstice, noon UTC
sun_lat,sun_lon=ctypes.c_float(),ctypes.c_float()

def rotate(q,v):
    # rotate points v (n,3) by unit quaternion q
    w,u=q[0],q[1:]
    t=2*np.cross(u,v)
    return v+w*t+np.cross(u,t)

while True:
    dt=clock.tick(60)/1000
    hours+=HOURS_PER_SECOND*dt
    if hours>=24:
        hours-=24
        yday=(yday+1)%365
    lib.led_sun_position(yday,hours,ctypes.byref(sun_lat),ctypes.byref(sun_lon))

    for e in pygame.event.get():
        if e.type==pygame.QUIT: quit()

    dx,dy=pygame.mouse.get_rel()
    q=qmul(q_axis([0,1,0],-dx*0.002),q)
    q=qmul(q_axis([1,0,0],-dy*0.002),q)

    lib.led_render_quat(
        ctypes.c_float(q[0]), ctypes.c_float(q[1]),
        ctypes.c_float(q[2]), ctypes.c_float(q[3]),
        sun_lat, sun_lon,
        rgb.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
    )


    # draw the ball as it sits in the room, front half only
    view=rotate(q,pts)
    screen.fill((0,0,0))
    for i,(x,y,z) in enumerate(view):
        if z<0: continue
        px=int(x*300+SCREEN//2)
        py=int(-y*300+SCREEN//2)
        pygame.draw.circle(screen,rgb[i*3:i*3+3].tolist(),(px,py),8)
    pygame.display.flip()
