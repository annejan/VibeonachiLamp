// led_engine.c
#include "led_engine.h"

#include <math.h>
#include <stdint.h>

#include "day_tex.h"
#include "globe_config.h"
#include "night_tex.h"

#define PI_F 3.14159265358979323846f
#define AXIAL_TILT (23.44f * PI_F / 180.0f)

// ================= types =================
typedef struct { float x,y,z; } vec3;
typedef struct { float w,x,y,z; } quat;

// ================= state =================
static vec3 leds[NUM_LEDS];
static int inited = 0;

// Built-in textures by default; led_set_textures() may replace them.
static const uint8_t *tex_day = day_tex, *tex_night = night_tex;
static int day_w = DAY_W, day_h = DAY_H, night_w = NIGHT_W, night_h = NIGHT_H;

// ================= math =================
static quat quat_inv(quat q){ return (quat){q.w,-q.x,-q.y,-q.z}; }

static quat quat_mul(quat a, quat b){
    return (quat){
        a.w*b.w - a.x*b.x - a.y*b.y - a.z*b.z,
        a.w*b.x + a.x*b.w + a.y*b.z - a.z*b.y,
        a.w*b.y - a.x*b.z + a.y*b.w + a.z*b.x,
        a.w*b.z + a.x*b.y - a.y*b.x + a.z*b.w
    };
}

static vec3 quat_rotate(quat q, vec3 v){
    quat p={0,v.x,v.y,v.z};
    quat r=quat_mul(quat_mul(q,p),quat_inv(q));
    return (vec3){r.x,r.y,r.z};
}

// Rotations take a precomputed cos/sin so the per-LED loop has no trig.
static vec3 rot_x(vec3 p,float c,float s){
    return (vec3){p.x,c*p.y-s*p.z,s*p.y+c*p.z};
}

// Subtracts the angle from atan2(z, x).
static vec3 rot_y(vec3 p,float c,float s){
    return (vec3){c*p.x+s*p.z,p.y,-s*p.x+c*p.z};
}

static float clamp(float v,float a,float b){
    return v<a?a:v>b?b:v;
}

// Geographic lat/lon (radians, east positive) to a unit vector in Earth
// coordinates. Inverse of xyz_to_uv() below.
static vec3 geo_to_xyz(float lat,float lon){
    return (vec3){cosf(lat)*cosf(lon), sinf(lat), -cosf(lat)*sinf(lon)};
}

// ================= init =================
// Same points, same order as holes_fibonacci() in BolDing.scad:
//   scad z = 1 - 2(i+0.5)/n, scad phi = 360 i / golden_ratio.
// Engine is y-up: engine (x, y, z) = scad (x, z, -y).
static void init_leds(void){
    const double golden = (1.0 + sqrt(5.0)) / 2.0;
    for(int i=0;i<NUM_LEDS;i++){
        double y   = 1.0 - 2.0*(i + 0.5)/NUM_LEDS;
        double r   = sqrt(fmax(0.0, 1.0 - y*y));
        double phi = fmod(2.0*M_PI*i/golden, 2.0*M_PI);
        leds[i]=(vec3){(float)(r*cos(phi)),(float)y,(float)(-r*sin(phi))};
    }
    inited=1;
}

// ================= UV =================
// Equirectangular texture: u = 0 at 180 W, u = 0.5 at Greenwich,
// v = 0 at the north pole.
static void xyz_to_uv(vec3 p,float* u,float* v){
    float lon=-atan2f(p.z,p.x);
    float lat=asinf(clamp(p.y,-1,1));

    *u = (lon + PI_F) / (2.0f * PI_F);
    *v = (PI_F/2.0f - lat) / PI_F;

    *u = clamp(*u,0,0.9999f);
    *v = clamp(*v,0,0.9999f);
}

// ================= area sample =================
static void sample_area(const uint8_t* tex,int w,int h,
                        float u,float v,int r,float* out){
    int cx=(int)(u*(w-1));
    int cy=(int)(v*(h-1));
    float acc[3]={0,0,0};
    int n=0;

    for(int dy=-r;dy<=r;dy++)
    for(int dx=-r;dx<=r;dx++){
        if(dx*dx+dy*dy>r*r) continue;
        int x=clamp(cx+dx,0,w-1);
        int y=clamp(cy+dy,0,h-1);
        int i=(y*w+x)*3;
        acc[0]+=tex[i];
        acc[1]+=tex[i+1];
        acc[2]+=tex[i+2];
        n++;
    }
    out[0]=acc[0]/n;
    out[1]=acc[1]/n;
    out[2]=acc[2]/n;
}

// ================= public API =================
int led_count(void){ return NUM_LEDS; }

void led_position(int i,float out[3]){
    if(!inited) init_leds();
    out[0]=leds[i].x; out[1]=leds[i].y; out[2]=leds[i].z;
}

void led_set_textures(const uint8_t* d,int dw,int dh,
                      const uint8_t* n,int nw,int nh){
    tex_day=d; day_w=dw; day_h=dh;
    tex_night=n; night_w=nw; night_h=nh;
}

void led_sun_position(int yday,float utc_hours,
                      float* sun_lat,float* sun_lon){
    float n = (float)(yday + 1);               // 1 = 1 January

    // Declination: minimum at the December solstice (~day 355).
    *sun_lat = -AXIAL_TILT * cosf(2.0f*PI_F/365.0f * (n + 10.0f));

    // Equation of time (minutes): solar noon is up to ~16 min off 12:00 UTC.
    float b = 2.0f*PI_F/365.0f * (n - 81.0f);
    float eot = 9.87f*sinf(2.0f*b) - 7.53f*cosf(b) - 1.5f*sinf(b);

    // The sun is overhead where local solar time is 12:00.
    float lon = (12.0f - utc_hours - eot/60.0f) * (PI_F/12.0f);
    lon = fmodf(lon + PI_F, 2.0f*PI_F);
    if(lon < 0) lon += 2.0f*PI_F;
    *sun_lon = lon - PI_F;
}

void led_render_quat(float qw,float qx,float qy,float qz,
                     float sun_lat,float sun_lon,
                     uint8_t* out){
    if(!inited) init_leds();

    quat q_cam={qw,qx,qy,qz};
    vec3 sun=geo_to_xyz(sun_lat,sun_lon);

    // Room -> Earth: axial tilt, then spin by the sun longitude, so the
    // subsolar meridian always faces room +X.
    float ct=cosf(AXIAL_TILT), st=sinf(AXIAL_TILT);
    float cs=cosf(sun_lon),    ss=sinf(sun_lon);

    for(int i=0;i<NUM_LEDS;i++){
        vec3 p=leds[i];

        // ball -> room (IMU)
        p=quat_rotate(q_cam,p);

        // room -> Earth
        p=rot_x(p,ct,st);
        p=rot_y(p,cs,ss);

        // lighting, in Earth coordinates
        float l=p.x*sun.x+p.y*sun.y+p.z*sun.z;
        l=clamp((l-0.1f)/0.9f,0,1);

        float u,v,d[3],n[3];
        xyz_to_uv(p,&u,&v);
        sample_area(tex_day,day_w,day_h,u,v,1,d);
        sample_area(tex_night,night_w,night_h,u,v,1,n);

        out[i*3+0]=(uint8_t)(d[0]*l+n[0]*(1-l));
        out[i*3+1]=(uint8_t)(d[1]*l+n[1]*(1-l));
        out[i*3+2]=(uint8_t)(d[2]*l+n[2]*(1-l));
    }
}
