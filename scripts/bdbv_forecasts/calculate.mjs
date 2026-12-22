import {estimateRtTrajectory} from './apparent_rt.mjs';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {createHash} from 'node:crypto';

const safeNum = value=>typeof value==='number'&&Number.isFinite(value)&&value>=0?value:null;
const FORECAST_DAY = 86400000;
const FORECAST_WEEK = 7 * FORECAST_DAY;
const FORECAST_HORIZONS = [1, 2];
const FORECAST_METRICS = [
  {key:'cases',label:'Reported confirmed cases',digits:0},
  {key:'deaths',label:'Reported deaths',digits:0},
  {key:'rt',label:'Apparent Rₜ',digits:2}
];
const FORECAST_MODELS = [
  {model:'baseline',history:1,project:(last)=>last},
  {model:'damped_trend',history:4,project:(last,first,horizon)=>{
    const slope = (last-first)/3;
    return last+slope*(horizon===1 ? .5 : .75);
  }}
];

function forecastWeekSeries(series,latestSunday,scope){
  const byDate = new Map(series.map(row=>[row.date,row]));
  const caseHistory = series.filter(row=>Date.parse(row.date)<=latestSunday&&safeNum(row.cases)!==null);
  const opening = scope==='national'?0:caseHistory[0]?.cases??0;
  const rt = estimateRtTrajectory(caseHistory.map(row=>({...row,cases:Math.max(0,row.cases-opening)})),scope);
  const rtByDate = new Map(rt.points.filter(point=>point.estimated).map(point=>[point.date,point.mean]));
  const asDate = time=>new Date(time).toISOString().slice(0,10);
  const weeks = [];
  const first = Math.max(Date.parse(series[0].date)+FORECAST_WEEK,latestSunday-29*FORECAST_WEEK);
  for(let end=latestSunday;end>=first;end-=FORECAST_WEEK){
    const date = asDate(end);
    const start = byDate.get(asDate(end-FORECAST_WEEK));
    const finish = byDate.get(date);
    const week = {date,cases:null,deaths:null,rt:null};
    for(const key of ['cases','deaths']){
      if(safeNum(start?.[key])===null||safeNum(finish?.[key])===null)continue;
      let previous = start[key];
      let comparable = true;
      for(let day=end-6*FORECAST_DAY;day<=end;day+=FORECAST_DAY){
        const value = byDate.get(asDate(day))?.[key];
        if(safeNum(value)===null)continue;
        if(value<previous)comparable=false;
        previous=value;
      }
      if(comparable)week[key]=finish[key]-start[key];
    }
    const warmup = scope==='national'?0:28*FORECAST_DAY;
    if(week.cases!==null&&end-Date.parse(caseHistory[0]?.date)>=warmup)week.rt=rtByDate.get(date)??null;
    weeks.unshift(week);
  }
  return weeks;
}

function forecastAt(weeks,index,key,model,horizon){
  const start = index-model.history+1;
  if(start<0)return null;
  const recent = weeks.slice(start,index+1).map(week=>week[key]);
  if(recent.some(value=>safeNum(value)===null))return null;
  return Math.max(0,model.project(Math.log1p(recent.at(-1)),Math.log1p(recent[0]),horizon,recent));
}

function fitLocalForecast(weeks,key,model,horizon){
  const last = weeks.length-1;
  const point = forecastAt(weeks,last,key,model,horizon);
  if(point===null)return null;
  const errors = [];
  for(let origin=0;origin+horizon<=last;origin++){
    const actual = weeks[origin+horizon][key];
    const previous = forecastAt(weeks,origin,key,model,horizon);
    if(previous!==null&&actual!==null)errors.push(Math.abs(Math.log1p(actual)-previous));
  }
  errors.sort((a,b)=>a-b);
  const rangeAt = error=>error==null?null:[Math.expm1(Math.max(0,point-error)),Math.expm1(point+error)];
  const error90 = errors.length>=8?errors[Math.ceil(errors.length*.9)-1]:null;
  const error95 = errors.length>=19?errors[Math.ceil((errors.length+1)*.95)-1]:null;
  return {
    model:model.model,estimate:Math.expm1(point),count:errors.length,range:rangeAt(error90>0?error90:null),
    range95:rangeAt(error95>0?error95:null),range50:rangeAt(error90>0?errors[Math.ceil(errors.length*.5)-1]:null)
  };
}

function currentNairobiDate(){
  const date = new Intl.DateTimeFormat('en-GB',{
    timeZone:'Africa/Nairobi',year:'numeric',month:'2-digit',day:'2-digit'
  }).formatToParts(new Date());
  const values = Object.fromEntries(date.map(({type,value})=>[type,value]));
  return [values.year,values.month,values.day].join('-');
}

const asDate = timestamp=>new Date(timestamp).toISOString().slice(0,10);
const exclude = new Set(['2026-05-21','2026-05-22','2026-05-23']);
const metrics = FORECAST_METRICS.map(item=>item.key);
const weightedMean = {model:'recent_weighted_mean',history:4,project:(_last,_first,_horizon,recent)=>
  Math.log1p(recent.reduce((sum,value,index)=>sum+(index+1)*value/10,0))};
const candidates = [
  ...FORECAST_MODELS,
  {model:'four_week_median',history:4,project:(_last,_first,_horizon,recent)=>{
    const values = recent.slice().sort((a,b)=>a-b);
    return Math.log1p((values[1]+values[2])/2);
  }},
  weightedMean
];

function locationForecast(location,series,cutoff){
  if(series.length<2)return null;
  const weeks = forecastWeekSeries(series,cutoff,location.scope);
  if(!weeks.length)return null;
  const observed = series.find(row=>row.date===asDate(cutoff));
  const base = {cases:observed?.cases??null,deaths:observed?.deaths??null};
  const forecasts = FORECAST_HORIZONS.map(horizon=>({
    horizon,week_end:asDate(cutoff+horizon*FORECAST_WEEK),
    metrics:Object.fromEntries(metrics.map(metric=>[
      metric,(location.scope==='national'&&metric!=='rt'?[...FORECAST_MODELS,weightedMean]:FORECAST_MODELS)
        .map(model=>fitLocalForecast(weeks,metric,model,horizon)).filter(Boolean)
    ]))
  }));
  for(const metric of ['cases','deaths']){
    const running = new Map();
    for(const round of forecasts){
      for(const row of round.metrics[metric]){
        const before = running.get(row.model)??base[metric];
        if(before===null)throw Error('Count forecast lacks a cumulative source total');
        row.cumulative = before+Math.round(row.estimate);
        running.set(row.model,row.cumulative);
      }
    }
  }
  if(!forecasts.some(round=>metrics.some(metric=>round.metrics[metric].length)))return null;
  return {result:{id:location.id,name:location.name,scope:location.scope,province:location.province,province_name:location.province_name,base,forecasts},weeks};
}

function benchmarks(location,weeks){
  const results = [];
  for(const metric of metrics){
    for(const horizon of FORECAST_HORIZONS){
      const errors = candidates.map(()=>[]);
      for(let origin=0;origin+horizon<weeks.length;origin++){
        const actual = weeks[origin+horizon][metric];
        if(actual===null)continue;
        const points = candidates.map(model=>forecastAt(weeks,origin,metric,model,horizon));
        if(points.some(point=>point===null))continue;
        points.forEach((point,index)=>errors[index].push(Math.abs(actual-Math.expm1(point))));
      }
      errors.forEach((series,index)=>{
        if(series.length===0)return;
        results.push({location:location.name,scope:location.scope,metric,horizon,model:candidates[index].model,
          matched_origins:series.length,mae:series.reduce((sum,error)=>sum+error,0)/series.length});
      });
    }
  }
  return results;
}

function csv(rows,columns){
  const cell = value=>'"'+String(value??'').replaceAll('"','""')+'"';
  return [columns.join(','),...rows.map(row=>columns.map(column=>cell(row[column])).join(','))].join('\n')+'\n';
}

const [nationalPath,geoPath,output,revision,reportRevision] = process.argv.slice(2);
const shaPattern = /^[a-f0-9]{40}$/;
if(!nationalPath||!geoPath||!output||!shaPattern.test(revision)||!shaPattern.test(reportRevision)){
  throw Error('Expected national input, geographic input, output directory and pinned source SHAs');
}
const currentDate = currentNairobiDate();
const country = JSON.parse(await readFile(nationalPath));
const latest = country.filter(row=>row.date<=currentDate&&!exclude.has(row.date)).at(-1);
if(!latest)throw Error('The national reporting series is empty');
const lastReport = new Date(latest.date+'T00:00:00Z');
const cutoff = lastReport.getTime()-lastReport.getUTCDay()*FORECAST_DAY;
const reference = asDate(cutoff);
if(Date.parse(currentDate)-cutoff>FORECAST_WEEK){
  console.log('Waiting for the national reports for the latest week');
  process.exit(0);
}
const roster = [
  {id:'national-cd',name:'DR Congo',scope:'national',province:null,series:country},
  ...JSON.parse(await readFile(geoPath))
];
const inputs = roster.map(location=>({...location,series:location.series.filter(row=>row.date<=reference&&!exclude.has(row.date))}));
const national = locationForecast(inputs[0],inputs[0].series,cutoff);
if(!national){
  console.log('Waiting for comparable national Sunday reports');
  process.exit(0);
}
const fitted = [national,...inputs.slice(1).map(place=>locationForecast(place,place.series,cutoff)).filter(Boolean)];
const issued = new Date().toISOString();
const inputHash = createHash('sha256').update(JSON.stringify(inputs)).digest('hex');
const locations = fitted.map(fit=>fit.result);
const trials = fitted.filter(fit=>fit.result.scope!=='zone').flatMap(fit=>benchmarks(fit.result,fit.weeks));
const base = {reference_date:reference,issued_at:issued,source_latest_report:latest.date,source_revision:revision,
  input_sha256:inputHash};
if(latest.original_sitrep_number){
  base.source_latest_original = {report_number:latest.original_sitrep_number,
    source_url:latest.original_source_url, source_pdf_sha256:latest.original_pdf_sha256};
}
const releaseHash = createHash('sha256').update(JSON.stringify({reference,inputHash,locations,trials})).digest('hex');
const archive = {schema_version:'ai-bdbv-geographic-forecasts-v2',...base,release_sha256:releaseHash,
  sitrep_archive_revision:reportRevision,locations};
const v1 = {schema_version:'ai-bdbv-national-forecasts-v1',...base,
  forecasts:national.result.forecasts.map(round=>({...round,metrics:Object.fromEntries(metrics.map(metric=>[
    metric,round.metrics[metric].filter(row=>row.model!==weightedMean.model)
      .map(({model,estimate,count,range})=>({model,estimate,count,range}))
  ]))}))};
const tableRows = locations.flatMap(place=>place.forecasts.flatMap(round=>metrics.flatMap(metric=>
  round.metrics[metric].map(row=>({
    ...base,release_sha256:releaseHash,sitrep_archive_revision:reportRevision,location_id:place.id,location:place.name,scope:place.scope,province:place.province,
    week_end:round.week_end,horizon_weeks:round.horizon,metric,model:row.model,estimate:row.estimate,
    cutoff_cumulative:place.base[metric],projected_cumulative:row.cumulative,
    lower_50:row.range50?.[0],upper_50:row.range50?.[1],lower_90:row.range?.[0],upper_90:row.range?.[1],
    lower_95:row.range95?.[0],upper_95:row.range95?.[1],historical_comparisons:row.count
  }))
)));
await mkdir(output,{recursive:true});
await Promise.all([
  writeFile(join(output,'national.json'),JSON.stringify(v1,null,2)+'\n'),
  writeFile(join(output,'geography.json'),JSON.stringify(archive)+'\n'),
  writeFile(join(output,'geography.csv'),csv(tableRows,[
    'reference_date','issued_at','source_revision','sitrep_archive_revision','input_sha256','release_sha256','location_id','location','scope','province','week_end',
    'horizon_weeks','metric','model','estimate','cutoff_cumulative','projected_cumulative','lower_50','upper_50',
    'lower_90','upper_90','lower_95','upper_95','historical_comparisons'
  ])),
  writeFile(join(output,'benchmark.csv'),csv(trials,[
    'location','scope','metric','horizon','model','matched_origins','mae'
  ]))
]);
console.log('Compiled forecasts for',locations.length,'locations with cutoff',reference);
