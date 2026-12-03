/* One process owns one filter and calls these entries on one event loop. */
#include "rtklib.h"
#include "correction.h"
#include "postfit.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>
#define API __declspec(dllexport)
typedef struct {int n; obsd_t obs[MAXOBS];} packet_t;
static rtk_t filter_state;
static nav_t nav;
static rtcm_t input[2];
static double map[2593],wet[2];
static int mode, period[32], counts[3], present[2593];
static float prediction[32][2880];
API void set_sidereal(const int *p,const float *v) {
    memcpy(period,p,sizeof(period));memcpy(prediction,v,sizeof(prediction));
}
API void correction_counts(int *dst) {memcpy(dst,counts,sizeof(counts));}
static eph_t history[2*MAXSAT];
static gtime_t stamp(double x) {
    gtime_t t={0}; t.time=(time_t)floor(x);t.sec=x-floor(x);return t;
}
static double seconds(gtime_t t) {return (double)t.time+t.sec;}
API int packet_size(void) {return sizeof(packet_t);}
API int start_engine(const char *config,const char *antex,double utc) {
    prcopt_t opt; pcvs_t ants={0}; pcv_t *ant;
    gtime_t now=utc2gpst(stamp(utc));
    resetsysopts();
    if(!loadopts(config,sysopts)||!readpcv(antex,&ants)) return 0;
    getsysopts(&opt,NULL,NULL);
    for(int i=0;i<2;i++) {
        ant=searchpcv(0,opt.anttype[i],now,&ants);
        if(!ant){free(ants.pcv);return 0;}
        opt.pcvr[i]=*ant;
        if(!init_rtcm(&input[i])){free(ants.pcv);return 0;}
        input[i].time=now;
    }
    for(int i=0;i<MAXSAT;i++){
        if((ant=searchpcv(i+1,"",now,&ants)))nav.pcvs[i]=*ant;
    }
    free(ants.pcv);
    nav.eph=history;nav.n=2*MAXSAT;
    rtkinit(&filter_state,&opt);return 1;
}
API int reset_connection(int role,double utc) {
    prcopt_t opt=filter_state.opt;
    free_rtcm(&input[role]);
    if(!init_rtcm(&input[role]))return 0;
    input[role].time=utc2gpst(stamp(utc));
    rtkfree(&filter_state);rtkinit(&filter_state,&opt);
    return 1;
}
API void set_map(const double *values) {for(int i=0;i<2593;i++){
    present[i]=isfinite(values[i]);map[i]=present[i]?values[i]:0;
}}
double hk_wet_path(gtime_t t,int base,const double *pos,const double *azel) {
    double m=0;
    if(!mode)return 0;
    tropmapf(t,pos,azel,&m);return wet[base]*m;
}
static int cell(const double *az,int obs,int base) {
    int a=(int)floor(fmod(az[obs*2]*R2D+360,360)/10);
    int e=(int)floor(az[obs*2+1]*R2D/5);
    if(e<0||a<0||a>=36)return 0;
    return 1+base*1296+a*18+(e>17?17:e);
}
double hk_phase_dd(gtime_t t,int ref,int target,const double *az,int ur,int br,int ut,int bt,int prefit) {
    static const double anchor[]={2026,10,14,0,0,0};
    double value=0;
    int complete=0;
    if(mode==2) {
        int a=cell(az,ur,0),b=cell(az,br,1),c=cell(az,ut,0),d=cell(az,bt,1);
        value=map[a]-map[b]-map[c]+map[d];
        complete=present[a]&&present[b]&&present[c]&&present[d];
    } else if(mode==3) {
        long long sec=llround(timediff(t,epoch2time(anchor)));
        int sats[]={ref,target}; double v[2];
        for(int i=0;i<2;i++){
            int k;
            if(satsys(sats[i],&k)!=SYS_GPS||k<1||k>32||period[k-1]<=0)goto count;
            int p=period[k-1];
            v[i]=prediction[k-1][((sec%p+p)%p)/30];
            if(!isfinite(v[i]))goto count;
        }
        complete=1;value=v[0]-v[1];
    } else return 0;
count:
    if(prefit){counts[0]++;counts[1]+=complete;counts[2]+=value!=0;}
    return value;
}
/* Input: one complete RTCM frame. Decode GPS L1 C/A only, as in training. */
API int hk_decode(int role,const unsigned char *data,int len,int staid,packet_t *p,double *utc) {
    rtcm_t *s=&input[role];int ret=0;
    for(int i=0;i<len;i++) ret=input_rtcm3(s,data[i]);
    if(ret==2 && satsys(s->ephsat,NULL)==SYS_GPS) {
        int sat=s->ephsat;
        eph_t eph=s->nav.eph[sat-1];
        if(history[sat-1].toe.time && timediff(eph.toe,history[sat-1].toe)<0) {
            if(timediff(eph.toe,history[MAXSAT+sat-1].toe)>=0)history[MAXSAT+sat-1]=eph;
        } else {
            if(timediff(eph.toe,history[sat-1].toe)!=0)history[MAXSAT+sat-1]=history[sat-1];
            history[sat-1]=eph;
        }
    }
    if(ret!=1)return 0;
    if(s->staid!=staid)return -1;
    p->n=0;
    for(int i=0;i<s->obs.n && p->n<MAXOBS;i++){
        obsd_t *o=&s->obs.data[i];
        if(satsys(o->sat,NULL)!=SYS_GPS)continue;
        for(int k=0;k<NFREQ+NEXOBS;k++){
            if(o->code[k]!=CODE_L1C)continue;
            obsd_t *v=&p->obs[p->n++];memset(v,0,sizeof(*v));v->time=o->time;
            v->sat=o->sat;v->rcv=role+1;v->code[0]=CODE_L1C;v->LLI[0]=o->LLI[k];
            v->P[0]=o->P[k];v->L[0]=o->L[k];v->D[0]=o->D[k];v->SNR[0]=o->SNR[k];break;
        }
    }
    if(!p->n)return 0;
    *utc=seconds(gpst2utc(p->obs[0].time));return 1;
}
static int by_sat(const void *a,const void *b){return ((const obsd_t*)a)->sat-((const obsd_t*)b)->sat;}
API int solve_pair(packet_t *rover,packet_t *base,int setting,double rw,double bw,double *out) {
    obsd_t obs[2*MAXOBS];
    hk_clear_postfit();
    memset(counts,0,sizeof(counts));mode=setting;wet[0]=rw;wet[1]=bw;
    memcpy(obs,rover->obs,sizeof(obsd_t)*rover->n);
    memcpy(obs+rover->n,base->obs,sizeof(obsd_t)*base->n);
    qsort(obs,rover->n,sizeof(obsd_t),by_sat);
    qsort(obs+rover->n,base->n,sizeof(obsd_t),by_sat);
    filter_state.sol.stat=SOLQ_NONE;
    if(!rtkpos(&filter_state,obs,rover->n+base->n,&nav)||!filter_state.sol.stat)return 0;
    for(int i=0;i<3;i++)out[i]=filter_state.sol.rr[i];
    out[3]=filter_state.sol.ns;out[4]=filter_state.sol.ratio;
    double pos[3],dr[3];ecef2pos(filter_state.opt.ru,pos);
    for(int i=0;i<3;i++)dr[i]=out[i]-filter_state.opt.ru[i];
    ecef2enu(pos,dr,out+5);
    return filter_state.sol.stat;
}


