/* QC geometry only, using project RTKLIB broadcast ephemeris routines.
 * No positioning, ambiguity fixing, or atmospheric estimation is performed. */
#include "rtklib.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int showmsg(const char *format, ...) {return 0;}
void settspan(gtime_t ts, gtime_t te) {}
void settime(gtime_t time) {}
int main(int argc,char **argv) {
    nav_t nav={0}; obs_t obs={0}; sta_t sta={0};
    FILE *fp,*out; char path[2048],sid[16]; int sat,prn,sys,i,j,ns=0,svh,ok;
    int sats[MAXSAT]; double ep[6],rs[6],dts[2],var; float row[5];
    gtime_t zero={0},t;
    if(argc!=7) {fprintf(stderr,"usage: nav_geometry YEAR MONTH DAY nav_list.txt out.bin sat_index.csv\n");return 2;}
    fp=fopen(argv[4],"r");if(!fp)return 3;
    while(fgets(path,sizeof(path),fp)){
        path[strcspn(path,"\r\n")]=0;if(!*path)continue;
        if(!readrnxt(path,0,zero,zero,0.0,"",&obs,&nav,&sta))fprintf(stderr,"nav read failed: %s\n",path);
    }
    fclose(fp);uniqnav(&nav);
    if(!nav.n){fprintf(stderr,"no broadcast ephemerides\n");return 4;}
    fp=fopen(argv[6],"w");if(!fp)return 5;
    fprintf(fp,"index,satellite\n");
    for(sat=1;sat<=MAXSAT;sat++){
        sys=satsys(sat,&prn);if(!(sys&(SYS_GPS|SYS_GAL|SYS_CMP)))continue;
        sats[ns]=sat;satno2id(sat,sid);fprintf(fp,"%d,%s\n",ns++,sid);
    }
    fclose(fp);out=fopen(argv[5],"wb");if(!out)return 6;
    ep[0]=atoi(argv[1]);ep[1]=atoi(argv[2]);ep[2]=atoi(argv[3]);ep[3]=ep[4]=ep[5]=0;
    t=epoch2time(ep);
    for(i=0;i<2880;i++)for(j=0;j<ns;j++){
        svh=-1;rs[0]=rs[1]=rs[2]=0;var=0;
        /* 75ms approximate flight time adequate for 15-degree QC screening;
         * these positions must not be used as precise geometric ranges. */
        ok=satpos(timeadd(t,30.0*i-0.075),timeadd(t,30.0*i),sats[j],EPHOPT_BRDC,&nav,rs,dts,&var,&svh);
        row[0]=(float)rs[0];row[1]=(float)rs[1];row[2]=(float)rs[2];
        row[3]=(float)svh;row[4]=(float)ok;fwrite(row,sizeof(float),5,out);
    }
    fclose(out);fprintf(stderr,"ephemerides=%d satellites=%d epochs=2880\n",nav.n,ns);
    freeobs(&obs);freenav(&nav,0xFF);return 0;
}
