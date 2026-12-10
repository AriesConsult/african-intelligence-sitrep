import {estimateRtTrajectory} from './apparent_rt.mjs';
import {readFile, writeFile} from 'node:fs/promises';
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

function forecastWeekSeries(national,latestSunday){
  const byDate = new Map(national.map(row=>[row.date,row]));
  const rt = estimateRtTrajectory(national.filter(row=>Date.parse(row.date)<=latestSunday),'national');
  const rtByDate = new Map(rt.points.filter(point=>point.estimated).map(point=>[point.date,point.mean]));
  const asDate = time=>new Date(time).toISOString().slice(0,10);
  const weeks = [];
  const first = Math.max(Date.parse(national[0].date)+FORECAST_WEEK,latestSunday-29*FORECAST_WEEK);
  for(let end=latestSunday;end>=first;end-=FORECAST_WEEK){
    const date = asDate(end);
    const start = byDate.get(asDate(end-FORECAST_WEEK));
    const finish = byDate.get(date);
    const week = {date,cases:null,deaths:null,rt:null};
    if(start&&finish){
      let previous = start;
      const comparable = {cases:true,deaths:true};
      for(let day=end-6*FORECAST_DAY;day<=end;day+=FORECAST_DAY){
        const report = byDate.get(asDate(day));
        if(!report)continue;
        for(const key of ['cases','deaths']){
          if(report[key]<previous[key])comparable[key]=false;
        }
        previous=report;
      }
      for(const key of ['cases','deaths']){
        if(comparable[key])week[key]=finish[key]-start[key];
      }
      if(comparable.cases)week.rt=rtByDate.get(date)??null;
    }
    weeks.unshift(week);
  }
  return weeks;
}

function forecastAt(weeks,index,key,model,horizon){
  const start = index-model.history+1;
  if(start<0)return null;
  const recent = weeks.slice(start,index+1).map(week=>week[key]);
  if(recent.some(value=>safeNum(value)===null))return null;
  return Math.max(0,model.project(Math.log1p(recent.at(-1)),Math.log1p(recent[0]),horizon));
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
  const error = errors.length>=8?errors[Math.ceil(errors.length*.9)-1]:null;
  return {model:model.model,estimate:Math.expm1(point),count:errors.length,
    range:error===null?null:[Math.expm1(Math.max(0,point-error)),Math.expm1(point+error)]};
}

function currentNairobiDate(){
  const date = new Intl.DateTimeFormat('en-GB',{
    timeZone:'Africa/Nairobi',year:'numeric',month:'2-digit',day:'2-digit'
  }).formatToParts(new Date());
  const values = Object.fromEntries(date.map(({type,value})=>[type,value]));
  return [values.year,values.month,values.day].join('-');
}

const [input,output,revision] = process.argv.slice(2);
if(!input||!output||!(/^[a-f0-9]{40}$/).test(revision))throw Error('Expected input JSON, output JSON and an INRB commit SHA');
const source = await readFile(input);
const currentDate = currentNairobiDate();
const exclude = new Set(['2026-05-21','2026-05-22','2026-05-23']);
const national = JSON.parse(source).filter(row=>row.date<=currentDate&&!exclude.has(row.date));
const latest = national.at(-1);
if(!latest)throw Error('The national reporting series is empty');
const lastReport = new Date(latest.date+'T00:00:00Z');
const cutoff = lastReport.getTime()-lastReport.getUTCDay()*FORECAST_DAY;
const issueDate = new Date(cutoff).toISOString().slice(0,10);
if(Date.parse(currentDate)-cutoff>FORECAST_WEEK){
  console.log('Waiting for the national reports for the latest week');
}else{
  const weeks = forecastWeekSeries(national,cutoff);
  const lastWeek = weeks.at(-1);
  if(!lastWeek||(lastWeek.cases===null&&lastWeek.deaths===null)){
    console.log('Waiting for comparable national Sunday reports');
  }else{
    const projections = FORECAST_HORIZONS.map(horizon=>({
      horizon,
      week_end:new Date(cutoff+horizon*FORECAST_WEEK).toISOString().slice(0,10),
      metrics:Object.fromEntries(FORECAST_METRICS.map(({key})=>[
        key,FORECAST_MODELS.map(model=>fitLocalForecast(weeks,key,model,horizon)).filter(Boolean)
      ]))
    }));
    const result = {
      schema_version:'ai-bdbv-national-forecasts-v1',
      reference_date:issueDate,
      issued_at:new Date().toISOString(),
      source_latest_report:latest.date,
      source_revision:revision,
      input_sha256:createHash('sha256').update(source).digest('hex'),
      forecasts:projections
    };
    await writeFile(output,JSON.stringify(result,null,2)+'\n');
    console.log('Computed national forecasts with reporting cutoff',issueDate);
  }
}
