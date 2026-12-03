#include "rtklib.h"
int main(int argc,char **argv){
    prcopt_t p;solopt_t s;filopt_t f;
    if(argc!=2)return 1;
    resetsysopts();if(!loadopts(argv[1],sysopts))return 2;
    getsysopts(&p,&s,&f);
    printf("{\"mode\":%d,\"nf\":%d,\"navsys\":%d,\"elmin_deg\":%.8g,\"dynamics\":%d,\"tide\":%d,"
           "\"iono\":%d,\"trop\":%d,\"sat_eph\":%d,\"receiver_pcv\":%d,\"AR_mode\":%d,\"ratio\":%g,"
           "\"minlock_epochs\":%d,\"max_age_s\":%g,\"maxinno_m\":%g,\"iterations\":%d,"
           "\"code_phase_ratio\":%g,\"phase_const_m\":%g,\"phase_elevation_m\":%g,\"prntrop\":%g,"
           "\"snr_rover\":%d,\"snr_base\":%d,\"antenna_rover\":\"%s\",\"antenna_base\":\"%s\"}\n",
           p.mode,p.nf,p.navsys,p.elmin*R2D,p.dynamics,p.tidecorr,p.ionoopt,p.tropopt,p.sateph,p.posopt[1],p.modear,p.thresar[0],
           p.minlock,p.maxtdiff,p.maxinno,p.niter,p.eratio[0],p.err[1],p.err[2],p.prn[2],p.snrmask.ena[0],p.snrmask.ena[1],p.anttype[0],p.anttype[1]);
    return 0;
}

int showmsg(const char *format,...){(void)format;return 0;}
void settspan(gtime_t start,gtime_t end){(void)start;(void)end;}
void settime(gtime_t t){(void)t;}
