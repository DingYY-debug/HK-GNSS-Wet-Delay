#include "rtklib.h"
#include "postfit.h"
#include <math.h>

typedef struct {
    int row, flag, invalid, exceeded;
    double residual, variance;
} warning_t;

typedef struct {
    int rows, count;
    double threshold;
    /* Same upper bound as vflg in relpos(). */
    warning_t warnings[MAXOBS*NFREQ*2+1];
} postfit_t;

static postfit_t reports[2];
static int fixed_candidate;

void hk_clear_postfit(void) {
    fixed_candidate=0;
    for (int i=0;i<2;i++) {
        reports[i].rows=-1;
        reports[i].count=0;
        reports[i].threshold=0;
    }
}

void hk_note_fixed_candidate(void) {
    fixed_candidate=1;
}

void hk_record_postfit(int fixed, const double *v, const double *R,
                       const int *flags, int n, double threshold) {
    postfit_t *p=&reports[fixed];
    p->rows=n;
    p->threshold=threshold;
    p->count=0;
    for (int i=0;i<n;i++) {
        double variance=R[i+i*n];
        int invalid=!isfinite(v[i]) || !isfinite(variance) || variance<=0;
        /* Match valpos's continue condition, including equality at the limit. */
        int exceeded=!(v[i]*v[i]<=threshold*threshold*variance);
        if (exceeded || invalid) {
            p->warnings[p->count++]=(warning_t){i,flags[i],invalid,exceeded,v[i],variance};
        }
    }
}

/* Borrowed until the next solve. rows=-1 means this stage was never checked. */
#ifdef _WIN32
__declspec(dllexport)
#endif
const warning_t *hk_read_postfit(int fixed, int *candidate,
        int *rows, int *count, double *threshold) {
    const postfit_t *p=&reports[fixed];
    *candidate=fixed_candidate;
    *rows=p->rows;
    *count=p->count;
    *threshold=p->threshold;
    return p->warnings;
}
