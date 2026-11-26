//----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------200
//	plasmaKernel_gpu_2
//----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------200

#ifdef DS_FULL
// Full double-single: every operation after the binary32 inputs is carried
// as a hi+lo pair, including exp(), using double-single-libm (C. Lauter,
// UTEP).  libmds_cuda.cuh is generated at build time from your checkout by
// tools/make_libmds_cuda.sh; it is not stored in this repository.
#include "libmds_cuda.cuh"
#endif

#ifdef DS_ARITHMETIC
// Double-single (compensated) fp32 primitives: represent a value as hi+lo to
// recover near-fp64 accuracy using only fp32 hardware (Knuth TwoSum / FMA TwoProd).
__device__ __forceinline__ float2 ds_twosum(float a, float b){
	float s = a + b;
	float bb = s - a;
	float err = (a - (s - bb)) + (b - bb);
	return make_float2(s, err);
}

__device__ __forceinline__ float2 ds_twoprod(float a, float b){
	float p = a * b;
	float err = fmaf(a, b, -p);
	return make_float2(p, err);
}

__device__ __forceinline__ float2 ds_add(float2 a, float2 b){
	float2 s = ds_twosum(a.x, b.x);
	float lo = s.y + a.y + b.y;
	float hi = s.x + lo;
	lo = lo - (hi - s.x);
	return make_float2(hi, lo);
}

__device__ __forceinline__ float2 ds_add_float(float2 a, float b){
	float2 s = ds_twosum(a.x, b);
	float lo = s.y + a.y;
	float hi = s.x + lo;
	lo = lo - (hi - s.x);
	return make_float2(hi, lo);
}
#endif

__global__ void kernel_gpu_cuda(par_str d_par_gpu,
								dim_str d_dim_gpu,
								box_str* d_box_gpu,
								FOUR_VECTOR* d_rv_gpu,
								fp* d_qv_gpu,
								FOUR_VECTOR* d_fv_gpu,
								FOUR_VECTOR* d_fvlo_gpu)	// low words of the output; used by DS_FULL only
{

	//--------------------------------------------------------------------------------------------------------------------------------------------------------------------------180
	//	THREAD PARAMETERS
	//--------------------------------------------------------------------------------------------------------------------------------------------------------------------------180

	int bx = blockIdx.x;																// get current horizontal block index (0-n)
	int tx = threadIdx.x;															// get current horizontal thread index (0-n)
	// int ax = bx*NUMBER_THREADS+tx;
	// int wbx = bx;
	int wtx = tx;

	//--------------------------------------------------------------------------------------------------------------------------------------------------------------------------180
	//	DO FOR THE NUMBER OF BOXES
	//--------------------------------------------------------------------------------------------------------------------------------------------------------------------------180

	if(bx<d_dim_gpu.number_boxes){
	// while(wbx<box_indexes_counter){

		//------------------------------------------------------------------------------------------------------------------------------------------------------160
		//	Extract input parameters
		//------------------------------------------------------------------------------------------------------------------------------------------------------160

		// parameters
		fp a2 = 2.0*d_par_gpu.alpha*d_par_gpu.alpha;

		// home box
		int first_i;
		FOUR_VECTOR* rA;
		FOUR_VECTOR* fA;
		__shared__ FOUR_VECTOR rA_shared[100];

		// nei box
		int pointer;
		int k = 0;
		int first_j;
		FOUR_VECTOR* rB;
		fp* qB;
		int j = 0;
		__shared__ FOUR_VECTOR rB_shared[100];
		__shared__ fp qB_shared[100];

#if defined(DS_ARITHMETIC) || defined(DS_FULL)
		// DS_ARITHMETIC: compensated (hi,lo) force accumulators, persisted across the nei box loop
		__shared__ float2 v_ds[100];
		__shared__ float2 x_ds[100];
		__shared__ float2 y_ds[100];
		__shared__ float2 z_ds[100];
#endif

		// common
		fp r2;
		fp u2;
		fp vij;
		fp fs;
		fp fxij;
		fp fyij;
		fp fzij;
		THREE_VECTOR d;

		//------------------------------------------------------------------------------------------------------------------------------------------------------160
		//	Home box
		//------------------------------------------------------------------------------------------------------------------------------------------------------160

		//----------------------------------------------------------------------------------------------------------------------------------140
		//	Setup parameters
		//----------------------------------------------------------------------------------------------------------------------------------140

		// home box - box parameters
		first_i = d_box_gpu[bx].offset;

		// home box - distance, force, charge and type parameters
		rA = &d_rv_gpu[first_i];
		fA = &d_fv_gpu[first_i];

		//----------------------------------------------------------------------------------------------------------------------------------140
		//	Copy to shared memory
		//----------------------------------------------------------------------------------------------------------------------------------140

		// home box - shared memory
		while(wtx<NUMBER_PAR_PER_BOX){
			rA_shared[wtx] = rA[wtx];
			wtx = wtx + NUMBER_THREADS;
		}
		wtx = tx;

		// synchronize threads  - not needed, but just to be safe
		__syncthreads();

#if defined(DS_ARITHMETIC) || defined(DS_FULL)
		// DS_ARITHMETIC: zero compensated accumulators once per home box
		while(wtx<NUMBER_PAR_PER_BOX){
			v_ds[wtx] = make_float2(0.0f, 0.0f);
			x_ds[wtx] = make_float2(0.0f, 0.0f);
			y_ds[wtx] = make_float2(0.0f, 0.0f);
			z_ds[wtx] = make_float2(0.0f, 0.0f);
			wtx = wtx + NUMBER_THREADS;
		}
		wtx = tx;
		__syncthreads();
#endif

		//------------------------------------------------------------------------------------------------------------------------------------------------------160
		//	nei box loop
		//------------------------------------------------------------------------------------------------------------------------------------------------------160

		// loop over neiing boxes of home box
		for (k=0; k<(1+d_box_gpu[bx].nn); k++){

			//----------------------------------------50
			//	nei box - get pointer to the right box
			//----------------------------------------50

			if(k==0){
				pointer = bx;													// set first box to be processed to home box
			}
			else{
				pointer = d_box_gpu[bx].nei[k-1].number;							// remaining boxes are nei boxes
			}

			//----------------------------------------------------------------------------------------------------------------------------------140
			//	Setup parameters
			//----------------------------------------------------------------------------------------------------------------------------------140

			// nei box - box parameters
			first_j = d_box_gpu[pointer].offset;

			// nei box - distance, (force), charge and (type) parameters
			rB = &d_rv_gpu[first_j];
			qB = &d_qv_gpu[first_j];

			//----------------------------------------------------------------------------------------------------------------------------------140
			//	Setup parameters
			//----------------------------------------------------------------------------------------------------------------------------------140

			// nei box - shared memory
			while(wtx<NUMBER_PAR_PER_BOX){
				rB_shared[wtx] = rB[wtx];
				qB_shared[wtx] = qB[wtx];
				wtx = wtx + NUMBER_THREADS;
			}
			wtx = tx;

			// synchronize threads because in next section each thread accesses data brought in by different threads here
			__syncthreads();

			//----------------------------------------------------------------------------------------------------------------------------------140
			//	Calculation
			//----------------------------------------------------------------------------------------------------------------------------------140

			// loop for the number of particles in the home box
			// for (int i=0; i<nTotal_i; i++){
			while(wtx<NUMBER_PAR_PER_BOX){

				// loop for the number of particles in the current nei box
				for (j=0; j<NUMBER_PAR_PER_BOX; j++){

					// r2 = rA[wtx].v + rB[j].v - DOT(rA[wtx],rB[j]); 
					// u2 = a2*r2;
					// vij= exp(-u2);
					// fs = 2.*vij;

					// d.x = rA[wtx].x  - rB[j].x;
					// fxij=fs*d.x;
					// d.y = rA[wtx].y  - rB[j].y;
					// fyij=fs*d.y;
					// d.z = rA[wtx].z  - rB[j].z;
					// fzij=fs*d.z;

					// fA[wtx].v +=  qB[j]*vij;
					// fA[wtx].x +=  qB[j]*fxij;
					// fA[wtx].y +=  qB[j]*fyij;
					// fA[wtx].z +=  qB[j]*fzij;



#if defined(DS_FULL)
					// DS_FULL: the whole interaction in double-single
					{
						float th, tl, ph, pl, qh, ql;
						float dh, dl, rh, rl, uh, ul, eh, el, fh, fl;
						float dxh, dxl, dyh, dyl, dzh, dzl;
						// r2 = v_A + v_B - dot(r_A, r_B)
						__libmds_mul_2_11(&th, &tl, rA_shared[wtx].x, rB_shared[j].x);
						__libmds_mul_2_11(&ph, &pl, rA_shared[wtx].y, rB_shared[j].y);
						__libmds_add_2_22(&dh, &dl, th, tl, ph, pl);
						__libmds_mul_2_11(&ph, &pl, rA_shared[wtx].z, rB_shared[j].z);
						__libmds_add_2_22(&dh, &dl, dh, dl, ph, pl);
						__libmds_add_2_11(&th, &tl, rA_shared[wtx].v, rB_shared[j].v);
						__libmds_add_2_22(&rh, &rl, th, tl, -dh, -dl);
						// vij = exp(-a2 * r2)
						__libmds_mul_2_12(&uh, &ul, -a2, rh, rl);
						expds(&eh, &el, uh, ul);
						// fs = 2 * vij (exact)
						fh = 2.0f * eh;
						fl = 2.0f * el;
						// d = r_A - r_B as exact pairs
						__libmds_add_2_11(&dxh, &dxl, rA_shared[wtx].x, -rB_shared[j].x);
						__libmds_add_2_11(&dyh, &dyl, rA_shared[wtx].y, -rB_shared[j].y);
						__libmds_add_2_11(&dzh, &dzl, rA_shared[wtx].z, -rB_shared[j].z);
						// accumulate q*vij and q*fs*d
						__libmds_mul_2_12(&qh, &ql, qB_shared[j], eh, el);
						__libmds_add_2_22(&v_ds[wtx].x, &v_ds[wtx].y, v_ds[wtx].x, v_ds[wtx].y, qh, ql);
						__libmds_mul_2_22(&ph, &pl, fh, fl, dxh, dxl);
						__libmds_mul_2_12(&qh, &ql, qB_shared[j], ph, pl);
						__libmds_add_2_22(&x_ds[wtx].x, &x_ds[wtx].y, x_ds[wtx].x, x_ds[wtx].y, qh, ql);
						__libmds_mul_2_22(&ph, &pl, fh, fl, dyh, dyl);
						__libmds_mul_2_12(&qh, &ql, qB_shared[j], ph, pl);
						__libmds_add_2_22(&y_ds[wtx].x, &y_ds[wtx].y, y_ds[wtx].x, y_ds[wtx].y, qh, ql);
						__libmds_mul_2_22(&ph, &pl, fh, fl, dzh, dzl);
						__libmds_mul_2_12(&qh, &ql, qB_shared[j], ph, pl);
						__libmds_add_2_22(&z_ds[wtx].x, &z_ds[wtx].y, z_ds[wtx].x, z_ds[wtx].y, qh, ql);
					}
#else
#ifdef DS_ARITHMETIC
					// DS_ARITHMETIC: compensated distance via TwoProd/TwoSum, fixes cancellation
					{
						float2 dxx = ds_twoprod(rA_shared[wtx].x, rB_shared[j].x);
						float2 dyy = ds_twoprod(rA_shared[wtx].y, rB_shared[j].y);
						float2 dzz = ds_twoprod(rA_shared[wtx].z, rB_shared[j].z);
						float2 dot_ds = ds_add(ds_add(dxx, dyy), dzz);
						float2 vsum_ds = ds_twosum(rA_shared[wtx].v, rB_shared[j].v);
						float2 negdot = make_float2(-dot_ds.x, -dot_ds.y);
						float2 r2_ds = ds_add(vsum_ds, negdot);
						r2 = r2_ds.x + r2_ds.y;
					}
#else
					r2 = (fp)rA_shared[wtx].v + (fp)rB_shared[j].v - DOT((fp)rA_shared[wtx],(fp)rB_shared[j]); 
#endif
					u2 = a2*r2;
					vij= exp(-u2);
					fs = 2*vij;

					d.x = (fp)rA_shared[wtx].x  - (fp)rB_shared[j].x;
					fxij=fs*d.x;
					d.y = (fp)rA_shared[wtx].y  - (fp)rB_shared[j].y;
					fyij=fs*d.y;
					d.z = (fp)rA_shared[wtx].z  - (fp)rB_shared[j].z;
					fzij=fs*d.z;

#ifdef DS_ARITHMETIC
					// DS_ARITHMETIC: force accumulation via DS addition, fixes compounding error over ~2,700 additions
					v_ds[wtx] = ds_add_float(v_ds[wtx], qB_shared[j]*vij);
					x_ds[wtx] = ds_add_float(x_ds[wtx], qB_shared[j]*fxij);
					y_ds[wtx] = ds_add_float(y_ds[wtx], qB_shared[j]*fyij);
					z_ds[wtx] = ds_add_float(z_ds[wtx], qB_shared[j]*fzij);
#else
					fA[wtx].v +=  (double)((fp)qB_shared[j]*vij);
					fA[wtx].x +=  (double)((fp)qB_shared[j]*fxij);
					fA[wtx].y +=  (double)((fp)qB_shared[j]*fyij);
					fA[wtx].z +=  (double)((fp)qB_shared[j]*fzij);
#endif
#endif

				}

				// increment work thread index
				wtx = wtx + NUMBER_THREADS;

			}

			// reset work index
			wtx = tx;

			// synchronize after finishing force contributions from current nei box not to cause conflicts when starting next box
			__syncthreads();

			//----------------------------------------------------------------------------------------------------------------------------------140
			//	Calculation END
			//----------------------------------------------------------------------------------------------------------------------------------140

		}

		// // increment work block index
		// wbx = wbx + NUMBER_BLOCKS;

		// // synchronize - because next iteration will overwrite current shared memory
		// __syncthreads();

		//------------------------------------------------------------------------------------------------------------------------------------------------------160
		//	nei box loop END
		//------------------------------------------------------------------------------------------------------------------------------------------------------160

#if defined(DS_FULL)
		// DS_FULL: write hi and lo words separately so the host can form hi+lo in double
		while(wtx<NUMBER_PAR_PER_BOX){
			fA[wtx].v += v_ds[wtx].x;  d_fvlo_gpu[first_i + wtx].v += v_ds[wtx].y;
			fA[wtx].x += x_ds[wtx].x;  d_fvlo_gpu[first_i + wtx].x += x_ds[wtx].y;
			fA[wtx].y += y_ds[wtx].x;  d_fvlo_gpu[first_i + wtx].y += y_ds[wtx].y;
			fA[wtx].z += z_ds[wtx].x;  d_fvlo_gpu[first_i + wtx].z += z_ds[wtx].y;
			wtx = wtx + NUMBER_THREADS;
		}
		wtx = tx;
#endif
#ifdef DS_ARITHMETIC
		// DS_ARITHMETIC: flush compensated (hi+lo) accumulators to global memory once per home box
		while(wtx<NUMBER_PAR_PER_BOX){
			fA[wtx].v += (fp)(v_ds[wtx].x + v_ds[wtx].y);
			fA[wtx].x += (fp)(x_ds[wtx].x + x_ds[wtx].y);
			fA[wtx].y += (fp)(y_ds[wtx].x + y_ds[wtx].y);
			fA[wtx].z += (fp)(z_ds[wtx].x + z_ds[wtx].y);
			wtx = wtx + NUMBER_THREADS;
		}
		wtx = tx;
#endif

	}

}
