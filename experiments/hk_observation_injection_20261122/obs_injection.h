/* All paths are metres. Inject decoded observables BEFORE SPP and relative RTK.
 * The event profile is deterministic and independent of solver coordinates. */
static int inj_mask=-1;
static double injP[2][MAXSAT],injL[2][MAXSAT];
static int inj_sec(gtime_t t){return (int)floor(fmod(time2gpst(t,NULL),86400.0)+.5)%86400;}
static int inj_log(int t){int s=t%3600;return s>=1100&&s<=1500;}
static double inj_profile(double t){
 double s=fmod(t,3600.0)-1200.0;
 if(s<0||s>=140)return 0;
 if(s<10)return .5*(1-cos(PI*s/10));
 if(s<130)return 1;
 return .5*(1+cos(PI*(s-130)/10));
}
static void inj_terms(double t,int receiver,const double *rr,const double *rs,double lambda,double *v){
 double pos[3],e[3],az[2],r,shift[3],enu[3]={0},xyz[3],amp,phi,scale=inj_profile(t);int k;
 for(k=0;k<3;k++)v[k]=0;
 if(scale==0)return;
 ecef2pos(rr,pos);r=geodist(rs,rr,e);if(r<=0)return;satazel(pos,e,az);
 /* Do not inject below the physical horizon; those signals cannot be used. */
 if(az[1]<=0)return;
 if(inj_mask&1)v[0]=(receiver==0?.005:-.005)*scale/sqrt(1-pow(6371.0/6373.0*cos(az[1]),2));
 if(receiver==0&&(inj_mask&2)){
  amp=.35*(.6+.4*cos(az[0]-PI/3));phi=4*PI*.3*sin(az[1])/lambda+.4;
  v[1]=scale*lambda/(2*PI)*atan2(amp*sin(phi),1+amp*cos(phi));
 }
 if(receiver==0&&(inj_mask&4)){
  k=((int)floor(t/3600.0))/8;if(k>2)k=2;enu[k]=.020*scale;enu2ecef(pos,enu,xyz);
  for(k=0;k<3;k++)shift[k]=rr[k]+xyz[k];
  v[2]=geodist(rs,shift,e)-r;
 }
}
static void inj_apply(rtk_t *rtk,obsd_t *out,const obsd_t *obs,int n,const nav_t *nav){
 double *rs,*dts,*var;int *svh,i,k,rc,t;double s,rr[3],v[3],vm[3],vp[3],rm[3],rp[3],freq,lam,dp,dl,dd,p0,l0,d0;
 static FILE *fp=NULL;
 if(inj_mask<0){FILE *f=fopen("injection.txt","r");inj_mask=0;if(f){if(fscanf(f,"%d",&inj_mask)!=1)exit(31);fclose(f);}if(inj_mask<0||inj_mask>7)exit(32);}
 memset(injP,0,sizeof(injP));memset(injL,0,sizeof(injL));memcpy(out,obs,n*sizeof(obsd_t));
 if(!inj_mask)return;
 t=inj_sec(obs[0].time);s=fmod(time2gpst(obs[0].time,NULL),86400.0);
 if(inj_profile(s)==0 && inj_profile(s-.5)==0 && inj_profile(s+.5)==0)return;
 rs=mat(6,n);dts=mat(2,n);var=mat(1,n);svh=imat(1,n);
 satposs(obs[0].time,obs,n,nav,rtk->opt.sateph,rs,dts,var,svh);
 if(!fp){fp=fopen("observed_injection.csv","w");if(!fp)exit(33);
  fprintf(fp,"sec,sat,receiver,ephemeris_ok,P0,P1,L0,L1,D0,D1,T_m,M_m,displacement_m,desired_P_m,desired_L_m,desired_D_Hz,actual_P_m,actual_L_m,actual_D_Hz,rx,ry,rz,sx,sy,sz,lambda\n");}
 for(i=0;i<n;i++){
  if(satsys(obs[i].sat,NULL)!=SYS_GPS)continue;rc=obs[i].rcv-1;if(rc<0||rc>1)exit(34);
  freq=sat2freq(obs[i].sat,obs[i].code[0],nav);
  if(freq<=0){
   static FILE *missing=NULL;if(!missing){missing=fopen("missing_signal.csv","w");if(!missing)exit(35);fprintf(missing,"sec,sat,receiver,code,P,L,D\n");}
   fprintf(missing,"%d,%d,%d,%d,%.17g,%.17g,%.17g\n",t,obs[i].sat,rc+1,obs[i].code[0],obs[i].P[0],obs[i].L[0],obs[i].D[0]);continue;
  }
  lam=CLIGHT/freq;
  for(k=0;k<3;k++){rr[k]=rc?rtk->opt.rb[k]:rtk->opt.ru[k];rm[k]=rs[i*6+k]-.5*rs[i*6+3+k];rp[k]=rs[i*6+k]+.5*rs[i*6+3+k];}
  for(k=0;k<3;k++)v[k]=vm[k]=vp[k]=0;
  if(norm(rs+6*i,3)>0){inj_terms(s,rc,rr,rs+6*i,lam,v);inj_terms(s-.5,rc,rr,rm,lam,vm);inj_terms(s+.5,rc,rr,rp,lam,vp);}
  dp=v[0]+v[2];dl=dp+v[1];dd=-((vp[0]+vp[1]+vp[2])-(vm[0]+vm[1]+vm[2]))/lam;
  p0=obs[i].P[0];l0=obs[i].L[0];d0=obs[i].D[0];
  if(p0!=0)out[i].P[0]+=dp;if(l0!=0)out[i].L[0]+=dl/lam;if(d0!=0)out[i].D[0]+=(float)dd;
  injP[rc][obs[i].sat-1]=p0?out[i].P[0]-p0:0;injL[rc][obs[i].sat-1]=l0?(out[i].L[0]-l0)*lam:0;
  fprintf(fp,"%d,%d,%d,%d,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g\n",t,obs[i].sat,rc+1,norm(rs+6*i,3)>0,p0,out[i].P[0],l0,out[i].L[0],d0,out[i].D[0],v[0],v[1],v[2],dp,dl,dd,injP[rc][obs[i].sat-1],injL[rc][obs[i].sat-1],d0?out[i].D[0]-d0:0,rr[0],rr[1],rr[2],rs[6*i],rs[6*i+1],rs[6*i+2],lam);
 }
 free(rs);free(dts);free(var);free(svh);
}
static void inj_dd(gtime_t time,const char *stage,int ref,int tar,int accept,double raw,double map,double ion,double wet,double amb,double residual){
 static FILE *fp=NULL;int t=inj_sec(time);if(!inj_log(t))return;
 if(!fp){fp=fopen("dd_components.csv","w");if(!fp)exit(36);fprintf(fp,"sec,stage,ref,target,accept,raw_m,map_m,ion_m,wet_m,ambiguity_m,residual_m,injected_P_m,injected_L_m\n");}
 fprintf(fp,"%d,%s,%d,%d,%d,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g\n",t,stage,ref,tar,accept,raw,map,ion,wet,amb,residual,
  injP[0][ref-1]-injP[1][ref-1]-injP[0][tar-1]+injP[1][tar-1],
  injL[0][ref-1]-injL[1][ref-1]-injL[0][tar-1]+injL[1][tar-1]);
}
