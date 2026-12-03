/* Analysis-only hooks. Optional model contains training data in metres. */
static int model_ready, trace_hour;
static int period[32];
static float prediction[32][2880];
static unsigned long long phase_rows, paired_rows, nonzero_rows;
static double sum_abs;
static FILE *ud_file, *dd_file;
static double delta_y[2][MAXSAT+1][2];

static void save_counts(void) {
    FILE *f=fopen("sidereal_counts.csv","w");
    if(!f) return;
    fprintf(f,"prefit_phase,paired_template,nonzero,sum_abs_m\n%llu,%llu,%llu,%.12f\n",
            phase_rows,paired_rows,nonzero_rows,sum_abs);
    fclose(f);
}
static void setup_analysis(void) {
    FILE *f;
    if(model_ready)return;
    model_ready=1;
    if((f=fopen("trace.flag","rb"))) {trace_hour=1;fclose(f);}
    if((f=fopen("sidereal.bin","rb"))) {
        if(fread(period,sizeof(int),32,f)!=32 ||
           fread(prediction,sizeof(float),32*2880,f)!=32*2880 || fgetc(f)!=EOF) exit(84);
        fclose(f);
    }
    atexit(save_counts);
}
static double sf_dd(gtime_t t,int ref,int target) {
    static const double anchor[]={2026,10,14,0,0,0};
    int i,k,sat[2]={ref,target},idx;
    long long d=(long long)llround(timediff(t,epoch2time(anchor)));
    int count=ld_iteration==0&&!strcmp(ld_stage,"prefit");
    double v[2];
    if(count)phase_rows++;
    for(i=0;i<2;i++) {
        if(satsys(sat[i],&k)!=SYS_GPS || k<1 || k>32 || !period[k-1])return 0;
        idx=(int)((d%period[k-1]+period[k-1])%period[k-1])/30;
        v[i]=prediction[k-1][idx];
        if(!isfinite(v[i]))return 0;
    }
    if(count) {paired_rows++;if(v[0]!=v[1])nonzero_rows++;sum_abs+=fabs(v[0]-v[1]);}
    return v[0]-v[1];
}
static int hour_sec(gtime_t t) {
    return (int)llround(fmod(time2gpst(t,NULL),86400.0));
}
static int wanted(gtime_t t) {
    int s=hour_sec(t);
    return trace_hour&&s>=18018&&s<21618;
}
static void save_leg(int sec,int base,int sat,double lat,double az,double el,double path,
                     double dy_phase,double dy_code) {
    if(!ud_file) {
        ud_file=fopen("legs.csv","w");if(!ud_file)exit(85);
        fputs("sec,base,sat,lat_deg,az_deg,el_deg,zwd_m,slant_m,dy_phase_m,dy_code_m\n",ud_file);
    }
    delta_y[base][sat][0]=dy_phase;
    delta_y[base][sat][1]=dy_code;
    fprintf(ud_file,"%d,%d,%d,%.10f,%.9f,%.9f,%.12f,%.12f,%.12f,%.12f\n",
            sec,base,sat,lat*R2D,az*R2D,el*R2D,wet_series[sec][base],path,dy_phase,dy_code);
}
static void save_dd(gtime_t t,int ref,int target,int type) {
    if(!dd_file) {
        dd_file=fopen("wet_dd.csv","w");if(!dd_file)exit(86);
        fputs("sec,ref,target,type,innovation_change_m\n",dd_file);
    }
    double change=delta_y[0][ref][type]-delta_y[1][ref][type]
                 -delta_y[0][target][type]+delta_y[1][target][type];
    fprintf(dd_file,"%d,%d,%d,%d,%.12f\n",hour_sec(t),ref,target,type,change);
}
