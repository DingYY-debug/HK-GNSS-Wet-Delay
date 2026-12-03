/* Encode a causal sample of the archived observation days for the transport test. */
#include "rtklib.h"
#include <stdio.h>
#include <stdlib.h>
static int write_frame(FILE *fp,rtcm_t *r,int type){
    return gen_rtcm3(r,type,0,0)&&fwrite(r->buff,1,r->nbyte,fp)==(size_t)r->nbyte;
}
int main(int argc,char **argv){
    if(argc!=8)return 1;
    double ep[]={2026,10,21,0,0,0};gtime_t t=epoch2time(ep);
    int duration=atoi(argv[7]);gtime_t end=timeadd(t,duration-1);
    static rtcm_t encoder;nav_t nav={0};obs_t obs={0};sta_t sta={0};
    if(!init_rtcm(&encoder))return 2;
    for(int i=1;i<=2;i++)readrnxt(argv[i],1,(gtime_t){0},(gtime_t){0},0,"",&obs,&nav,&sta);
    if(nav.n<4)return 3;
    for(int role=0;role<2;role++) {
        if(readrnxt(argv[3+role],role+1,t,end,0,"",&obs,&nav,&sta)<=0)return 4;
        sortobs(&obs);
        FILE *fp=fopen(argv[5+role],"wb");if(!fp)return 5;
        encoder.time=t;encoder.staid=101+role;
        for(int sat=1;sat<=32;sat++) {
            int best=-1;
            for(int i=0;i<nav.n;i++) {
                eph_t e=nav.eph[i];
                if(e.sat!=sat||timediff(e.ttr,t)>0||fabs(timediff(e.toe,t))>7200)continue;
                if(best<0||timediff(e.ttr,nav.eph[best].ttr)>0)best=i;
            }
            if(best<0)continue;
            encoder.ephsat=sat;encoder.nav.eph[sat-1]=nav.eph[best];
            if(!write_frame(fp,&encoder,1019))return 6;
        }
        int count=0;
        for(int j=0;j<obs.n;){
            gtime_t epoch=obs.data[j].time;encoder.time=epoch;encoder.obs.n=0;
            do {
                if(satsys(obs.data[j].sat,NULL)==SYS_GPS&&encoder.obs.n<MAXOBS)
                    encoder.obs.data[encoder.obs.n++]=obs.data[j];
                j++;
            }while(j<obs.n&&timediff(obs.data[j].time,epoch)<0.001);
            if(!write_frame(fp,&encoder,1077))return 7;
            count++;
        }
        fclose(fp);freeobs(&obs);if(count!=duration)return 8;
    }
    return 0;
}
