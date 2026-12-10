/* Source method retained from existing African Intelligence classic dashboard.
 * APPARENT R_t only: reconstructed proxy incidence from cumulative reports,
 * NOT verified onset-date daily incidence and NOT source-reconciled model results. */
function daysBetween(a,b){return Math.round((Date.parse(b+'T00:00:00Z')-Date.parse(a+'T00:00:00Z'))/86400000);}
const RT_SERIAL_MEAN = 15.3;
const RT_SERIAL_SD = 9.3;
const RT_MAX_LAG = 60;
const RT_PRIOR_MEAN = 5.0;
const RT_PRIOR_SD = 5.0;
const RT_PRIOR_SHAPE = (RT_PRIOR_MEAN/RT_PRIOR_SD)**2;
const RT_PRIOR_RATE = RT_PRIOR_MEAN/(RT_PRIOR_SD**2);
const RT_LEVEL = {
  national:{window:7,  minLambda:10},
  province:{window:14, minLambda:5},
  zone:{window:21, minLambda:3.5},
};
let rtWeightCache = null;


// Lanczos log-gamma + regularized lower incomplete gamma (Numerical Recipes style).
function logGamma(z){
  const c=[676.5203681218851,-1259.1392167224028,771.32342877765313,-176.61502916214059,12.507343278686905,-0.13857109526572012,9.984369578019571e-6,1.5056327351493116e-7];
  if(z<0.5) return Math.log(Math.PI)-Math.log(Math.sin(Math.PI*z))-logGamma(1-z);
  z-=1; let x=0.9999999999998099;
  for(let i=0;i<c.length;i++) x+=c[i]/(z+i+1);
  const t=z+c.length-0.5;
  return 0.5*Math.log(2*Math.PI)+(z+0.5)*Math.log(t)-t+Math.log(x);
}
function regularizedGammaP(a,x){
  if(!(a>0) || x<0) return NaN;
  if(x===0) return 0;
  const gln=logGamma(a), EPS=1e-12, ITMAX=200, FPMIN=1e-300;
  if(x<a+1){
    let ap=a, sum=1/a, del=sum;
    for(let n=1;n<=ITMAX;n++){
      ap+=1; del*=x/ap; sum+=del;
      if(Math.abs(del)<Math.abs(sum)*EPS) break;
    }
    return Math.min(1,Math.max(0,sum*Math.exp(-x+a*Math.log(x)-gln)));
  }
  let b=x+1-a, c=1/FPMIN, d=1/b, h=d;
  for(let i=1;i<=ITMAX;i++){
    const an=-i*(i-a); b+=2; d=an*d+b; if(Math.abs(d)<FPMIN)d=FPMIN;
    c=b+an/c; if(Math.abs(c)<FPMIN)c=FPMIN; d=1/d;
    const del=d*c; h*=del; if(Math.abs(del-1)<EPS) break;
  }
  const q=Math.exp(-x+a*Math.log(x)-gln)*h;
  return Math.min(1,Math.max(0,1-q));
}
function gammaCdf(x,shape,rate){ return x<=0?0:regularizedGammaP(shape,rate*x); }
function gammaQuantile(p,shape,rate){
  if(p<=0) return 0; if(p>=1) return Infinity;
  let lo=0, hi=Math.max(1,shape/rate + 8*Math.sqrt(shape)/(rate||1));
  while(gammaCdf(hi,shape,rate)<p && hi<1e5) hi*=2;
  for(let i=0;i<90;i++){
    const mid=(lo+hi)/2;
    if(gammaCdf(mid,shape,rate)<p) lo=mid; else hi=mid;
  }
  return (lo+hi)/2;
}
function serialIntervalWeights(){
  if(rtWeightCache) return rtWeightCache;
  const shape=(RT_SERIAL_MEAN/RT_SERIAL_SD)**2;
  const rate=RT_SERIAL_MEAN/(RT_SERIAL_SD**2);
  const w=[];
  for(let d=1;d<=RT_MAX_LAG;d++){
    const lower=d===1?0:d-0.5, upper=d+0.5;
    w.push(Math.max(0,gammaCdf(upper,shape,rate)-gammaCdf(lower,shape,rate)));
  }
  const total=w.reduce((a,b)=>a+b,0)||1;
  rtWeightCache=w.map(x=>x/total);
  return rtWeightCache;
}
function isoAddDays(d,n){ const x=new Date(d+'T00:00:00Z'); x.setUTCDate(x.getUTCDate()+n); return x.toISOString().slice(0,10); }
function denseIncidenceFromCumulative(series){
  const obs=(series||[]).filter(p=>p&&p.date&&Number.isFinite(+p.cases)).map(p=>({date:p.date,cases:+p.cases})).sort((a,b)=>a.date.localeCompare(b.date));
  if(!obs.length) return {rows:[],revisionTotal:0};
  const uniq=[]; obs.forEach(p=>{ if(uniq.length&&uniq[uniq.length-1].date===p.date) uniq[uniq.length-1]=p; else uniq.push(p); });
  const values=new Map(); let revisionTotal=0;
  values.set(uniq[0].date,Math.max(0,uniq[0].cases));
  for(let i=1;i<uniq.length;i++){
    const prev=uniq[i-1], cur=uniq[i];
    const gap=Math.max(1,daysBetween(prev.date,cur.date));
    const delta=cur.cases-prev.cases;
    if(delta<0) revisionTotal+=-delta;
    const inc=delta>0?delta/gap:0;
    for(let k=1;k<=gap;k++) values.set(isoAddDays(prev.date,k),inc);
  }
  const start=uniq[0].date,end=uniq[uniq.length-1].date, rows=[];
  for(let d=start;d<=end;d=isoAddDays(d,1)) rows.push({date:d,incidence:values.get(d)||0});
  return {rows,revisionTotal};
}
function estimateRtTrajectory(series,level='zone'){
  const cfg=RT_LEVEL[level]||RT_LEVEL.zone;
  const dense=denseIncidenceFromCumulative(series), rows=dense.rows, w=serialIntervalWeights();
  if(!rows.length) return {points:[],latest:null,dense,config:cfg};
  const I=rows.map(r=>r.incidence), lambda=new Array(I.length).fill(0);
  for(let t=0;t<I.length;t++){
    let v=0; for(let lag=1;lag<=Math.min(RT_MAX_LAG,t);lag++) v+=I[t-lag]*w[lag-1];
    lambda[t]=v;
  }
  const points=[];
  for(let t=0;t<I.length;t++){
    const from=Math.max(0,t-cfg.window+1);
    let K=0,L=0;
    for(let j=from;j<=t;j++){ K+=I[j]; L+=lambda[j]; }
    if(L<cfg.minLambda || t<7){ points.push({date:rows[t].date,estimated:false,K,L}); continue; }
    const shape=RT_PRIOR_SHAPE+K, rate=RT_PRIOR_RATE+L;
    const mean=shape/rate, lower=gammaQuantile(.025,shape,rate), upper=gammaQuantile(.975,shape,rate);
    const pGt1=1-gammaCdf(1,shape,rate);
    const provisional=daysBetween(rows[t].date,rows[rows.length-1].date)<=2;
    points.push({date:rows[t].date,estimated:true,mean,lower,upper,pGt1,K,L,shape,rate,provisional});
  }
  return {points,latest:points[points.length-1]||null,dense,config:cfg};
}
export {estimateRtTrajectory};
