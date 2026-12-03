/* Arrays store zenith wet path in metres, rover then base. A missing or expired
   prior contributes zero and leaves the audited hydrostatic prediction intact. */
static double wet_series[86400][2];
static int wet_mode=-1;
static double wet_path(gtime_t t,int base,const double *pos,const double *azel) {
    FILE *fp;
    int s=(int)floor(fmod(time2gpst(t,NULL),86400.0)+0.5)%86400;
    double m=0.0;
    if(wet_mode<0) {
        fp=fopen("wet_mode.txt","r");
        if(!fp || fscanf(fp,"%d",&wet_mode)!=1 || wet_mode<0 || wet_mode>3)exit(61);
        fclose(fp);
        fp=fopen("wet.bin","rb");
        if(!fp || fread(wet_series,sizeof(wet_series),1,fp)!=1 || fgetc(fp)!=EOF)exit(62);
        fclose(fp);
    }
    /* Watermark in UTC seconds relative to this GPST midnight. For the outage
       replay the last delivered cycle is held back beyond its valid bracket. */
    int utc=s-18,slot=(int)floor(utc/21600.0)*21600;
    int init=slot-43200;
    if(wet_mode==2 || (wet_mode==3 && utc>=43200 && utc<46800))init-=21600;
    if(wet_mode==0 || utc-init>=64800)return 0.0;
    tropmapf(t,pos,azel,&m);
    if(!isfinite(m)||m<=0 || !(wet_series[s][base]>0.0))exit(63);
    return wet_series[s][base]*m;
}
