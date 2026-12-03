/* Read-only audit bridge: no estimator state is changed. Enable with
 * RTKLIB_FULL_AUDIT=1. The CSV and binary schema is documented in SCHEMA.md.
 * Scope: non-ionosphere-free relative processing, including raw single/dual frequency. */
static FILE *ld_ud=NULL,*ld_dd=NULL,*ld_skip=NULL,*ld_call=NULL,*ld_bin=NULL,*ld_events=NULL;
static int ld_init=0,ld_iteration=-1;
static unsigned int ld_seq=0,ld_uid=0,ld_ids[2][MAXSAT][NFREQ*2];
static const char *ld_stage="unspecified";
static void ld_close(void) {
 if(ld_ud)fclose(ld_ud);if(ld_dd)fclose(ld_dd);if(ld_skip)fclose(ld_skip);
 if(ld_call)fclose(ld_call);if(ld_bin)fclose(ld_bin);if(ld_events)fclose(ld_events);
}
static int ld_open(void) {
 const char *s;if(ld_init)return ld_ud!=NULL;ld_init=1;
 s=getenv("RTKLIB_FULL_AUDIT");if(!s||strcmp(s,"1"))return 0;
 ld_ud=fopen("ledger_ud.csv","w");ld_dd=fopen("ledger_dd.csv","w");
 ld_skip=fopen("ledger_rejected.csv","w");ld_call=fopen("ledger_calls.csv","w");ld_bin=fopen("ledger_matrices.bin","wb");ld_events=fopen("ledger_events.csv","w");
 if(!ld_ud||!ld_dd||!ld_skip||!ld_call||!ld_bin||!ld_events){fprintf(stderr,"ledger open failure\n");exit(2);}atexit(ld_close);
 fprintf(ld_ud,"uid,gpst,endpoint,sat,kind,slot,freq_hz,observed_m,geometry_m,clock_m,dry_m,antenna_pco_offset_m,antenna_pcv_m,y_m,los_x,los_y,los_z,az_rad,el_rad,rr_x,rr_y,rr_z,tide_dx,tide_dy,tide_dz\n");
 fprintf(ld_dd,"call,row,accepted,ref,target,kind,slot,uid_r_ref,uid_b_ref,uid_r_target,uid_b_target,raw_dd_m,iono_m,wet_m,ambiguity_m,residual_m,reason\n");
 fprintf(ld_skip,"gpst,call,stage,endpoint,sat,kind,slot,reason\n");
 fprintf(ld_call,"call,gpst,stage,iteration,nv,nx,H_present,ionoopt,tropopt,dt,baseline_m\n");
 fprintf(ld_events,"gpst,event,dynamics,rover_obs,base_obs,message\n");
 return 1;
}
static void ld_reject(gtime_t time,int base,int sat,int kind,int slot,const char *reason) {
 char t[64],id[16];if(!ld_open())return;time2str(time,t,3);satno2id(sat,id);
 fprintf(ld_skip,"%s,%u,%s,%d,%s,%d,%d,%s\n",t,base<0?ld_seq:0,ld_stage,base,id,kind,slot,reason);
}
static void ld_spp_event(gtime_t time,int dynamics,int nu,int nr,const char *msg) {
 char t[64],text[256];int i;if(!ld_open())return;time2str(time,t,3);
 strncpy(text,msg,sizeof(text)-1);text[sizeof(text)-1]=0;
 for(i=0;text[i];i++)if(text[i]==','||text[i]=='\n'||text[i]=='\r')text[i]=';';
 fprintf(ld_events,"%s,SPP_FAILURE,%d,%d,%d,%s\n",t,dynamics,nu,nr,text);
}
static void ld_undiff(int base,const obsd_t *obs,const prcopt_t *opt,
 const double *freq,const double *y,double geometry,double clock,double dry,
 const double *dant,const double *azel,const double *los,const double *rr,const double *rr0) {
 int k,f,nf=NF(opt);double value,pco[NFREQ];char t[64],sat[16];
 if(!ld_open())return;
 if(opt->ionoopt==IONOOPT_IFLC){fprintf(stderr,"ledger IFLC unsupported\n");exit(2);}
 antmodel(opt->pcvr+base,opt->antdel[base],azel,0,pco);time2str(obs->time,t,3);satno2id(obs->sat,sat);
 for(k=0;k<nf*2;k++) {
  f=k%nf;
  if(y[k]==0.0){ld_reject(obs->time,base,obs->sat,k<nf?0:1,f+1,
   freq[f]==0?"missing_frequency":testsnr(base,f,azel[1],obs->SNR[f]*SNR_UNIT,&opt->snrmask)?"snr_mask":
   (k<nf?obs->L[f]==0:obs->P[f]==0)?"missing_observable":"zero_residual_sentinel");continue;}
  value=k<nf?obs->L[f]*CLIGHT/freq[f]:obs->P[f];ld_ids[base][obs->sat-1][k]=++ld_uid;
  fprintf(ld_ud,"%u,%s,%d,%s,%s,%d,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g\n",
   ld_uid,t,base,sat,k<nf?"phase":"code",f+1,freq[f],value,geometry,clock,dry,pco[f],dant[f]-pco[f],y[k],
   los[0],los[1],los[2],azel[0],azel[1],rr[0],rr[1],rr[2],rr[0]-rr0[0],rr[1]-rr0[1],rr[2]-rr0[2]);
 }
}
static void ld_pair(int row,int accept,int ref,int tar,int f,int nf,double raw,double ion,double wet,double amb,double v) {
 char a[16],b[16];if(!ld_open())return;satno2id(ref,a);satno2id(tar,b);
 fprintf(ld_dd,"%u,%d,%d,%s,%s,%s,%d,%u,%u,%u,%u,%.17g,%.17g,%.17g,%.17g,%.17g,%s\n",
 ld_seq,accept?row:-1,accept,a,b,f<nf?"phase":"code",f%nf+1,
 ld_ids[0][ref-1][f],ld_ids[1][ref-1][f],ld_ids[0][tar-1][f],ld_ids[1][tar-1][f],
 raw,ion,wet,amb,v,accept?"accepted":"innovation_limit");
}
static void ld_matrices(rtk_t *rtk,double dt,double bl,int n,const double *x,const double *v,const double *H,const double *R) {
 unsigned int header[4];char time[64];if(!ld_open())return;time2str(rtk->sol.time,time,3);
 fprintf(ld_call,"%u,%s,%s,%d,%d,%d,%d,%d,%d,%.17g,%.17g\n",ld_seq,time,ld_stage,ld_iteration,n,rtk->nx,H!=NULL,rtk->opt.ionoopt,rtk->opt.tropopt,dt,bl);
 header[0]=ld_seq;header[1]=n;header[2]=rtk->nx;header[3]=H?1:0;
 if(fwrite(header,sizeof(unsigned int),4,ld_bin)!=4||fwrite(x,sizeof(double),rtk->nx,ld_bin)!=(size_t)rtk->nx||fwrite(v,sizeof(double),n,ld_bin)!=(size_t)n||
 fwrite(R,sizeof(double),n*n,ld_bin)!=(size_t)n*n||(H&&fwrite(H,sizeof(double),rtk->nx*n,ld_bin)!=(size_t)rtk->nx*n)) {
 fprintf(stderr,"ledger matrix write failure\n");exit(2);}
}
