/* One filter and one paired epoch per process, as in bridge.c. */
void hk_clear_postfit(void);
void hk_note_fixed_candidate(void);
void hk_record_postfit(int fixed, const double *v, const double *R,
                       const int *flags, int n, double threshold);
