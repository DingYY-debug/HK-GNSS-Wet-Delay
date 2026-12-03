/* Compact, read-only record of a phase DD at the first prefit iteration.
   9 uint32 words, then 4 float32 words, native little endian on this host. */
static void trace_phase_row(gtime_t time,int accept,int ref,int target,const double *az,
                            int ur,int br,int ut,int bt,double ri,double rj,double residual){
    static FILE *fp=NULL;
    unsigned int w[9];float x[4];int idx[4]={ur,br,ut,bt},p,q,sys,i;
    double tow=time2gpst(time,NULL);
    if(strcmp(ld_stage,"fixed_postfit"))return;
    sys=satsys(ref,&p);satsys(target,&q);
    if(sys!=SYS_GPS&&sys!=SYS_CMP)return;
    if(!fp){fp=fopen("candidates.bin","wb");if(!fp)exit(3);}
    w[0]=(unsigned int)floor(fmod(tow,86400)+0.5)%86400;
    w[1]=(sys==SYS_CMP?64:0)+p;w[2]=(sys==SYS_CMP?64:0)+q;w[3]=accept;
    for(i=0;i<4;i++){
        int a=(int)floor(fmod(az[2*idx[i]]*R2D+360.0,360.0)/10.0);
        int e=(int)floor(az[2*idx[i]+1]*R2D/5.0);
        w[4+i]=((i%2)*2+(sys==SYS_CMP))*648+a*18+(e>17?17:e)+1;
    }
    {float residual_m=(float)residual; memcpy(&w[8],&residual_m,4);}
    x[0]=(float)az[2*ur+1];x[1]=(float)az[2*ut+1];x[2]=(float)ri;x[3]=(float)rj;
    if(fwrite(w,sizeof(*w),9,fp)!=9||fwrite(x,sizeof(*x),4,fp)!=4)exit(4);
}
