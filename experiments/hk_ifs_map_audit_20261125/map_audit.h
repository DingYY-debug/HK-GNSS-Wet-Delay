/* GPS L1: fit and deployment use indices 1..648 (rover) / 1297..1944 (base). */
static int mp_mode=-1, mp_have[2593];
static double mp_grid[2593];
static void mp_load(void){
    int cell,n=0; double mm; FILE *f;
    if(mp_mode>=0) return;
    f=fopen("audit_mode.txt","r");
    if(!f || fscanf(f,"%d",&mp_mode)!=1 || mp_mode<0 || mp_mode>2) exit(71);
    fclose(f); f=fopen("candidate_map.txt","r"); if(!f) exit(72);
    while(fscanf(f,"%d%lf",&cell,&mm)==2){
        if(cell<1 || cell>2592 || mp_have[cell] || !isfinite(mm)) exit(73);
        mp_have[cell]=1; mp_grid[cell]=mm*.001; ++n;
    }
    fclose(f); if(n!=793) exit(74);
}
typedef struct { double old,smooth; int covered,blend; } mp_prediction;
static int mp_cell(int base,int a,int e){ return base*1296+((a+36)%36)*18+e+1; }
static mp_prediction mp_node(const double *az,int i,int base){
    mp_prediction p={0}; double x=fmod(az[2*i]*R2D+360.,360.)/10., y=az[2*i+1]*R2D/5.;
    if(y<0) return p;
    int e=(int)floor(y); if(e>17)e=17;
    int id=mp_cell(base,(int)floor(x),e);p.covered=mp_have[id];
    p.old=p.smooth=mp_grid[id];if(!p.covered)return p;
    x-=.5; y=fmax(0.,fmin(17.,y-.5));
    int a0=(int)floor(x),e0=(int)floor(y),e1=e0<17?e0+1:17;
    double dx=x-a0,dy=y-e0;
    int cells[]={mp_cell(base,a0,e0),mp_cell(base,a0+1,e0),mp_cell(base,a0,e1),mp_cell(base,a0+1,e1)};
    for(int j=0;j<4;j++)if(!mp_have[cells[j]])return p;
    p.blend=1;p.smooth=(1-dy)*((1-dx)*mp_grid[cells[0]]+dx*mp_grid[cells[1]])+dy*((1-dx)*mp_grid[cells[2]]+dx*mp_grid[cells[3]]);
    return p;
}
static mp_prediction mp_dd(const double *az,int ur,int br,int ut,int bt){
    mp_load();mp_prediction a=mp_node(az,ur,0),b=mp_node(az,br,1),c=mp_node(az,ut,0),d=mp_node(az,bt,1);
    mp_prediction p={a.old-b.old-c.old+d.old,a.smooth-b.smooth-c.smooth+d.smooth,
        a.covered+b.covered+c.covered+d.covered,a.blend+b.blend+c.blend+d.blend};return p;
}
static double candidate_dd(const double *az,int ur,int br,int ut,int bt){
    mp_prediction p=mp_dd(az,ur,br,ut,bt);return mp_mode==0?0.:mp_mode==1?p.old:p.smooth;
}
static void mp_log(gtime_t time,const char *stage,int iter,int fixed,int accept,double residual,
                   const double *az,int ur,int br,int ut,int bt){
    static FILE *fp=NULL;
    if(fixed ? strcmp(stage,"float_postfit")!=0 :
       (strcmp(stage,"prefit")!=0 || iter!=0))return;
    mp_prediction p=mp_dd(az,ur,br,ut,bt);
    /* Native little endian, six float32 words: day second, signed candidate values and support. */
    float r[]={(float)((int)floor(fmod(time2gpst(time,NULL),86400.)+.5)%86400),
               (float)(residual*1000),(float)(p.old*1000),(float)(p.smooth*1000),
               (float)p.covered,(float)(accept?p.blend:-1)};
    if(!fp){fp=fopen("audit.bin","wb");if(!fp)exit(75);}
    if(fwrite(r,sizeof(r),1,fp)!=1)exit(76);
}

