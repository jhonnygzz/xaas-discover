/* Build: gcc -O2 -march=native -I$LIBMDS_DIR lavamd_cpu_accuracy.c \
            $LIBMDS_DIR/exp.c $LIBMDS_DIR/log.c -lm -o lavamd_cpu_accuracy
   Run:   ./lavamd_cpu_accuracy [boxes1d]     (default 4)

   Part 1 compares each variant with a long-double reference computed on
   the same binary32 inputs.  Part 2 repeats the comparison against a
   reference computed on inputs generated in double, which is what a
   separate fp64 build of Rodinia does; there the input rounding (up to
   4e-8 per value) hides the difference between the variants.

   CPU re-implementation of Rodinia lavaMD's force loop, used to study
   accuracy of fp32, partial double-single (the thesis kernel) and full
   double-single (with libmds expds) against a long-double reference
   computed on the SAME binary32 inputs. */
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <time.h>
#include "libmds.h"
#include "libmds_internal.h"
#define NP 100
typedef struct { float v,x,y,z; } F4;
static int B; static int NB;
static F4 *rv; static float *qv;
static int nei(int b, int *out){ int bx=b%B, by=(b/B)%B, bz=b/(B*B), n=0;
  for(int dz=-1;dz<=1;dz++)for(int dy=-1;dy<=1;dy++)for(int dx=-1;dx<=1;dx++){
    int X=bx+dx,Y=by+dy,Z=bz+dz; if(X<0||Y<0||Z<0||X>=B||Y>=B||Z>=B) continue; out[n++]=X+B*(Y+B*Z);} return n; }
static double now(){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+1e-9*t.tv_nsec;}
#define A2 0.5
/* reference in long double, on the float inputs */
static double *rvd_v,*rvd_x,*rvd_y,*rvd_z,*qvd;
static void refd(long double *o){ int nb[27];
  for(int l=0;l<NB;l++){ int n=nei(l,nb); for(int k=0;k<n;k++){ int a0=l*NP,b0=nb[k]*NP;
    for(int i=0;i<NP;i++) for(int j=0;j<NP;j++){ int a=a0+i,b=b0+j;
      long double r2=(long double)rvd_v[a]+rvd_v[b]-((long double)rvd_x[a]*rvd_x[b]+(long double)rvd_y[a]*rvd_y[b]+(long double)rvd_z[a]*rvd_z[b]);
      long double vij=expl(-(long double)A2*r2), fs=2*vij; long double *f=o+4*a;
      f[0]+=qvd[b]*vij; f[1]+=qvd[b]*fs*(rvd_x[a]-rvd_x[b]); f[2]+=qvd[b]*fs*(rvd_y[a]-rvd_y[b]); f[3]+=qvd[b]*fs*(rvd_z[a]-rvd_z[b]);} } } }
static void ref(long double *o){ int nb[27];
  for(int l=0;l<NB;l++){ int n=nei(l,nb); for(int k=0;k<n;k++){ F4*ra=rv+l*NP,*rb=rv+nb[k]*NP; float*qb=qv+nb[k]*NP;
    for(int i=0;i<NP;i++) for(int j=0;j<NP;j++){
      long double r2=(long double)ra[i].v+rb[j].v-((long double)ra[i].x*rb[j].x+(long double)ra[i].y*rb[j].y+(long double)ra[i].z*rb[j].z);
      long double vij=expl(-(long double)A2*r2), fs=2*vij;
      long double *f=o+4*(l*NP+i); f[0]+=qb[j]*vij; f[1]+=qb[j]*fs*((long double)ra[i].x-rb[j].x);
      f[2]+=qb[j]*fs*((long double)ra[i].y-rb[j].y); f[3]+=qb[j]*fs*((long double)ra[i].z-rb[j].z);} } } }
static void f64(double *o){ int nb[27];
  for(int l=0;l<NB;l++){ int n=nei(l,nb); for(int k=0;k<n;k++){ F4*ra=rv+l*NP,*rb=rv+nb[k]*NP; float*qb=qv+nb[k]*NP;
    for(int i=0;i<NP;i++) for(int j=0;j<NP;j++){
      double r2=(double)ra[i].v+rb[j].v-((double)ra[i].x*rb[j].x+(double)ra[i].y*rb[j].y+(double)ra[i].z*rb[j].z);
      double vij=exp(-A2*r2), fs=2*vij; double *f=o+4*(l*NP+i);
      f[0]+=qb[j]*vij; f[1]+=qb[j]*(fs*((double)ra[i].x-rb[j].x)); f[2]+=qb[j]*(fs*((double)ra[i].y-rb[j].y)); f[3]+=qb[j]*(fs*((double)ra[i].z-rb[j].z));} } } }
static void f32(float *o){ int nb[27];
  for(int l=0;l<NB;l++){ int n=nei(l,nb); for(int k=0;k<n;k++){ F4*ra=rv+l*NP,*rb=rv+nb[k]*NP; float*qb=qv+nb[k]*NP;
    for(int i=0;i<NP;i++) for(int j=0;j<NP;j++){
      float r2=ra[i].v+rb[j].v-(ra[i].x*rb[j].x+ra[i].y*rb[j].y+ra[i].z*rb[j].z);
      float vij=expf(-0.5f*r2), fs=2*vij; float *f=o+4*(l*NP+i);
      f[0]+=qb[j]*vij; f[1]+=qb[j]*(fs*(ra[i].x-rb[j].x)); f[2]+=qb[j]*(fs*(ra[i].y-rb[j].y)); f[3]+=qb[j]*(fs*(ra[i].z-rb[j].z));} } } }
/* thesis kernel: DS distance, collapsed to float, float exp, DS accumulation of float products */
static void dsp(double *o){ int nb[27];
  for(int l=0;l<NB;l++){ float acc[NP][8]; memset(acc,0,sizeof acc); int n=nei(l,nb);
   for(int k=0;k<n;k++){ F4*ra=rv+l*NP,*rb=rv+nb[k]*NP; float*qb=qv+nb[k]*NP;
    for(int i=0;i<NP;i++) for(int j=0;j<NP;j++){ float h,lo,h2,l2,h3,l3,dh,dl,vh,vl,rh,rl;
      __libmds_mul_2_11(&h,&lo,ra[i].x,rb[j].x); __libmds_mul_2_11(&h2,&l2,ra[i].y,rb[j].y); __libmds_add_2_22(&dh,&dl,h,lo,h2,l2);
      __libmds_mul_2_11(&h3,&l3,ra[i].z,rb[j].z); __libmds_add_2_22(&dh,&dl,dh,dl,h3,l3);
      __libmds_add_2_11(&vh,&vl,ra[i].v,rb[j].v); __libmds_add_2_22(&rh,&rl,vh,vl,-dh,-dl);
      float r2=rh+rl; float vij=expf(-0.5f*r2), fs=2*vij; float c[4]={qb[j]*vij,qb[j]*(fs*(ra[i].x-rb[j].x)),qb[j]*(fs*(ra[i].y-rb[j].y)),qb[j]*(fs*(ra[i].z-rb[j].z))};
      for(int t=0;t<4;t++) __libmds_add_2_12(&acc[i][2*t],&acc[i][2*t+1],c[t],acc[i][2*t],acc[i][2*t+1]); } }
   for(int i=0;i<NP;i++) for(int t=0;t<4;t++) o[4*(l*NP+i)+t]=(double)acc[i][2*t]+(double)acc[i][2*t+1]; } }
/* full DS: everything after the inputs in double-single, exp via libmds */
static void dsf(double *o){ int nb[27];
  for(int l=0;l<NB;l++){ float acc[NP][8]; memset(acc,0,sizeof acc); int n=nei(l,nb);
   for(int k=0;k<n;k++){ F4*ra=rv+l*NP,*rb=rv+nb[k]*NP; float*qb=qv+nb[k]*NP;
    for(int i=0;i<NP;i++) for(int j=0;j<NP;j++){ float h,lo,h2,l2,h3,l3,dh,dl,vh,vl,rh,rl,uh,ul,eh,el,fh,fl,ch,cl;
      __libmds_mul_2_11(&h,&lo,ra[i].x,rb[j].x); __libmds_mul_2_11(&h2,&l2,ra[i].y,rb[j].y); __libmds_add_2_22(&dh,&dl,h,lo,h2,l2);
      __libmds_mul_2_11(&h3,&l3,ra[i].z,rb[j].z); __libmds_add_2_22(&dh,&dl,dh,dl,h3,l3);
      __libmds_add_2_11(&vh,&vl,ra[i].v,rb[j].v); __libmds_add_2_22(&rh,&rl,vh,vl,-dh,-dl);
      uh=-0.5f*rh; ul=-0.5f*rl;                      /* exact: power of two */
      expds(&eh,&el,uh,ul);                          /* vij */
      __libmds_mul_2_12(&ch,&cl,qb[j],eh,el);        /* q*vij */
      __libmds_add_2_22(&acc[i][0],&acc[i][1],acc[i][0],acc[i][1],ch,cl);
      fh=2*eh; fl=2*el;                              /* fs, exact */
      float dd[3], ddl[3]; /* d = rA - rB as an exact double-single pair */
      for(int t=0;t<3;t++){ float a=(t==0?ra[i].x:t==1?ra[i].y:ra[i].z), b=(t==0?rb[j].x:t==1?rb[j].y:rb[j].z); float s,e; __libmds_add_2_11(&s,&e,a,-b); dd[t]=s; ddl[t]=e; }
      for(int t=0;t<3;t++){ float ph,pl; __libmds_mul_2_22(&ph,&pl,fh,fl,dd[t],ddl[t]); __libmds_mul_2_12(&ch,&cl,qb[j],ph,pl);
        __libmds_add_2_22(&acc[i][2*t+2],&acc[i][2*t+3],acc[i][2*t+2],acc[i][2*t+3],ch,cl);} } }
   for(int i=0;i<NP;i++) for(int t=0;t<4;t++) o[4*(l*NP+i)+t]=(double)acc[i][2*t]+(double)acc[i][2*t+1]; } }
/* for DS-full we also keep the hi+lo pair in double to see its true accuracy */
static void report(const char*name,int m,long double*R,double*Y){ long double num=0,den=0; double mx=0,sum=0;
  for(int i=0;i<m;i++){ long double e=fabsl(Y[i]-R[i]); num+=e*e; den+=R[i]*R[i]; double r=(double)(e/fabsl(R[i])); if(r>mx)mx=r; sum+=r; }
  printf("%-26s normwise %.2e   mean rel %.2e   max rel %.2e\n",name,(double)sqrtl(num/den),sum/m,mx); }
int main(int argc,char**argv){ B=argc>1?atoi(argv[1]):4; NB=B*B*B; int m=4*NB*NP;
  rv=malloc(sizeof(F4)*NB*NP); qv=malloc(sizeof(float)*NB*NP); srand(2);
  for(int i=0;i<NB*NP;i++){ rv[i].v=(rand()%10+1)/10.0; rv[i].x=(rand()%10+1)/10.0; rv[i].y=(rand()%10+1)/10.0; rv[i].z=(rand()%10+1)/10.0; }
  for(int i=0;i<NB*NP;i++) qv[i]=(rand()%10+1)/10.0;
  { int N=NB*NP; rvd_v=malloc(8*N);rvd_x=malloc(8*N);rvd_y=malloc(8*N);rvd_z=malloc(8*N);qvd=malloc(8*N); srand(2);
    for(int i=0;i<N;i++){ rvd_v[i]=(rand()%10+1)/10.0; rvd_x[i]=(rand()%10+1)/10.0; rvd_y[i]=(rand()%10+1)/10.0; rvd_z[i]=(rand()%10+1)/10.0; }
    for(int i=0;i<N;i++) qvd[i]=(rand()%10+1)/10.0; }
  long double*R=calloc(m,sizeof(long double)); double*D=calloc(m,8),*Y=calloc(m,8); float*F=calloc(m,4);
  double t; ref(R);
  t=now(); f64(D); double t64=now()-t; report("fp64 (same float inputs)",m,R,D);
  t=now(); f32(F); double t32=now()-t; for(int i=0;i<m;i++)Y[i]=F[i]; report("fp32",m,R,Y);
  memset(Y,0,8*m); t=now(); dsp(Y); double tp=now()-t; report("DS partial (thesis kernel)",m,R,Y);
  memset(Y,0,8*m); t=now(); dsf(Y); double tf=now()-t; report("DS full (libmds expds)",m,R,Y);
  { long double*RD=calloc(m,sizeof(long double)); refd(RD); printf("-- against a reference on double-generated inputs (original method):\n");
    for(int i=0;i<m;i++)Y[i]=F[i]; memset(F,0,4*m); f32(F); for(int i=0;i<m;i++)Y[i]=F[i]; report("fp32",m,RD,Y);
    memset(Y,0,8*m); dsp(Y); report("DS partial (thesis kernel)",m,RD,Y); memset(Y,0,8*m); dsf(Y); report("DS full (libmds expds)",m,RD,Y); }
  printf("CPU time ratios to fp32: fp64 %.2f  DS partial %.2f  DS full %.2f  (boxes1d=%d)\n",t64/t32,tp/t32,tf/t32,B);
  /* original method: fp64 on double-generated inputs vs reference on float inputs */
  { srand(2); double*D2=calloc(m,8); F4*keep=rv; (void)keep; /* emulate by perturbation size */
    double dmax=0; for(int i=0;i<10;i++){ double a=(i+1)/10.0; double r=fabs((double)(float)a-a)/a; if(r>dmax)dmax=r; }
    printf("input rounding of (k/10) to binary32: up to %.2e relative per input\n",dmax); free(D2);} 
  /* effect of the input mismatch in the original method: fp64 run on double-generated inputs */
  return 0; }
