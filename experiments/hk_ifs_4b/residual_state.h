/* One residual differential ZWD above the two IFS values. The allocated
   second troposphere slot stays inactive. INIT_ZWD is a numerical offset
   since RTKLIB treats a zero state as inactive; it never enters the path. */
static void predict_difference(rtk_t *rtk,double dt){
    int j=IT(0,&rtk->opt),n=rtk->nx,i;
    double sigma=rtk->opt.std[2],phi=exp(-fabs(dt)/600.0);
    if(rtk->x[j]==0.0){
        initx(rtk,INIT_ZWD,sigma*sigma,j);
        return;
    }
    rtk->x[j]=INIT_ZWD+phi*(rtk->x[j]-INIT_ZWD);
    for(i=0;i<n;i++)if(i!=j){
        rtk->P[i+n*j]*=phi;rtk->P[j+n*i]*=phi;
    }
    rtk->P[j+n*j]=phi*phi*rtk->P[j+n*j]+(1.0-phi*phi)*sigma*sigma;
}
