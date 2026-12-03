/* pilot: the auxiliary pass records geometry only. No MHM is loaded. */
static double slant_path(const obsd_t *o,int endpoint,const double *ae,double range,double original){
    static double totals[10771][2][33];
    static unsigned char seen[10771][2][33];
    static FILE *geo=NULL;
    static int mode=-1;
    int sec=(int)floor(fmod(time2gpst(o->time,NULL),86400.0)+0.5), prn=0;
    if(satsys(o->sat,&prn)!=SYS_GPS||prn<1||prn>32||sec<30||sec>10800) exit(41);
    if(mode<0){
        const char *arm=getenv("SLANT_ARM");
        if(!arm)exit(42);
        mode=!strcmp(arm,"geometry")?0:1;
        if(!mode){
            geo=fopen("sight.csv","w");if(!geo)exit(43);
            fprintf(geo,"s,station,prn,az,el,range\n");
        }else{
            FILE *in=fopen("paths.bin","rb");
            if(!in || fread(totals,sizeof(double),10771*2*33,in)!=10771*2*33)exit(44);
            fclose(in);
        }
    }
    if(!mode){
        if(!seen[sec-30][endpoint][prn]++){
            fprintf(geo,"%d,%d,%d,%.12f,%.12f,%.3f\n",sec,endpoint,prn,ae[0],ae[1],range);
        }
        return original;
    }
    if(!(totals[sec-30][endpoint][prn]>0.0))exit(45);
    const double swd=totals[sec-30][endpoint][prn];
    if (!geo) {
        geo=fopen("applied.csv","w");
        if (!geo) exit(46);
        fprintf(geo,"s,station,prn,native_shd_m,external_swd_m,total_m\n");
    }
    if (!seen[sec-30][endpoint][prn]) {
        seen[sec-30][endpoint][prn]=1;
        fprintf(geo,"%d,%d,%d,%.15g,%.15g,%.15g\n",sec,endpoint,prn,original,swd,original+swd);
    }
    return original+swd;
}
