/* A frozen map in mm is converted to metres once. Unknown cells return zero.
 * Full training design rank is required by train_mode_maps.m before deployment. */
static double mode_map[2593];
static int mode_ready;
static void load_mode_map(void) {
    FILE *f; int id,n=0;double mm;
    if(mode_ready)return;
    f=fopen("candidate_map.txt","r");
    if(f) {
        while(fscanf(f,"%d%lf",&id,&mm)==2) {
            if(id<1||id>2592||!isfinite(mm))exit(22);
            mode_map[id]=mm*0.001;n++;
        }
        fclose(f);if(n!=793)exit(23);
    }
    f=fopen("loaded_map.csv","w");if(!f)exit(24);
    fprintf(f,"loaded_cells\n%d\n",n);fclose(f);
    mode_ready=1;
}
static double direction_value(const double *az,int obs,int base) {
    int a=(int)floor(fmod(az[2*obs]*R2D+360.0,360.0)/10.0);
    int el=(int)floor(az[2*obs+1]*R2D/5.0);
    if(a<0||a>35||el<0)return 0.0;
    return mode_map[base*1296+a*18+(el>17?17:el)+1];
}
static double candidate_dd(const double *az,int ur,int br,int ut,int bt) {
    load_mode_map();
    return direction_value(az,ur,0)-direction_value(az,br,1)
         - direction_value(az,ut,0)+direction_value(az,bt,1);
}
