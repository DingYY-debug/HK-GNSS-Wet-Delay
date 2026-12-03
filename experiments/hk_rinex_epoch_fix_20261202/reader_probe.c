/* Emit the GPS observation epoch and satellite actually delivered by readrnx(). */
#include <stdio.h>
#include <math.h>
#include "rtklib.h"

int main(int argc, char **argv) {
    obs_t obs={0};
    nav_t nav={0};
    sta_t sta={0};
    int i,j,k,prn;
    if (argc!=2 || readrnx(argv[1],1,"",&obs,&nav,&sta)<=0) return 2;
    for (i=0;i<obs.n;i++) {
        if (satsys(obs.data[i].sat,&prn)!=SYS_GPS) continue;
        j=(int)floor(fmod(time2gpst(obs.data[i].time,NULL),86400.0)+0.5);
        printf("%d,%d",j,prn);
        for (k=0;k<NFREQ+NEXOBS;k++)
            printf(",%u,%.3f,%.3f,%u",obs.data[i].code[k],obs.data[i].P[k],
                   obs.data[i].L[k],obs.data[i].LLI[k]);
        putchar('\n');
    }
    freeobs(&obs);
    freenav(&nav,0xFF);
    return 0;
}

