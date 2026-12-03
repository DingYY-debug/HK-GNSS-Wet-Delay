/* Predictions (m) at 30-second bin centres; consecutive centres must belong to
 * a common qualified arc. Directions are stored as unit east/north/up vectors. */
static int ort_ready, ort_period[32];
static float ort_value[32][2880],ort_los[32][2880][2][3];
static unsigned char ort_link[32][2880]; /* link from bin i to i+1 */
static unsigned long long ort_n,ort_hit,ort_nonzero;
static void ort_counts(void){
    FILE *f=fopen("application.csv","w"); if(!f)exit(87);
    fprintf(f,"prefit,matched_dd,nonzero_dd\n%llu,%llu,%llu\n",ort_n,ort_hit,ort_nonzero);fclose(f);
}
static void ort_init(void){
    if(ort_ready)return;
    FILE *f=fopen("template.bin","rb");if(!f)exit(85);
    if(fread(ort_period,sizeof(int),32,f)!=32||fread(ort_value,sizeof(ort_value),1,f)!=1||fgetc(f)!=EOF)exit(85);
    fclose(f);f=fopen("geometry.bin","rb");if(!f||fread(ort_los,sizeof(ort_los),1,f)!=1||
        fread(ort_link,sizeof(ort_link),1,f)!=1||fgetc(f)!=EOF)exit(85);
    fclose(f);atexit(ort_counts);ort_ready=1;
}
static int ort_star(int sat,long long sec,const double *az,int ur,int br,double *value){
    int prn;
    if(satsys(sat,&prn)!=SYS_GPS||prn<1||prn>32)return 0;
    int p=prn-1,period=ort_period[p];if(period<=0||period>86400)return 0;
    int phase=(int)((sec%period+period)%period)-15;
    if(phase<0)return 0;
    int i=phase/30,r=phase%30;
    if(i>=2880||!isfinite(ort_value[p][i]))return 0;
    if(r&&(i+1>=2880||!ort_link[p][i]||!isfinite(ort_value[p][i+1])))return 0;
    double t=r/30.0;
    for(int k=0;k<2;k++){
        int j=(k?br:ur)*2;
        double v[]={cos(az[j+1])*sin(az[j]),cos(az[j+1])*cos(az[j]),sin(az[j+1])};
        double dot=0,n=0;
        for(int h=0;h<3;h++){
            double z=ort_los[p][i][k][h];
            if(r)z+=t*(ort_los[p][i+1][k][h]-z);
            dot+=z*v[h];n+=z*z;
        }
        if(!(n>0&&dot/sqrt(n)>=cos(.25*D2R)))return 0;
    }
    *value=ort_value[p][i];if(r)*value+=t*(ort_value[p][i+1]-*value);return 1;
}
static double ort_dd(gtime_t time,int ref,int sat,const double *az,int ur,int br,int ut,int bt){
    static const double anchor[]={2026,10,14,0,0,0};ort_init();
    long long sec=(long long)llround(timediff(time,epoch2time(anchor)));
    int count=ld_iteration==0&&!strcmp(ld_stage,"prefit");
    double a,b;
    if(count)ort_n++;
    if(!ort_star(ref,sec,az,ur,br,&a)||!ort_star(sat,sec,az,ut,bt,&b))return 0;
    if(count){ort_hit++;if(a!=b)ort_nonzero++;}
    return a-b;
}

