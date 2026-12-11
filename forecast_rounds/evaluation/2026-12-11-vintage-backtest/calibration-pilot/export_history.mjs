import {readFile} from 'node:fs/promises';
import {exclude,forecastWeekSeries} from '../study/models.mjs';

const root='forecast_evaluation';
const data=JSON.parse(await readFile(root+'/output/Vintage_manifest.json','utf8'));
const histories={};
for(const origin of data.origins){
  if(origin.status!=='loaded')continue;
  const national=JSON.parse(await readFile(root+'/vintages/'+origin.cutoff+'/national.json','utf8'));
  const available=national.filter(row=>row.date<=origin.cutoff&&!exclude.has(row.date));
  if(available.length)histories[origin.cutoff]=forecastWeekSeries(available,Date.parse(origin.cutoff),'national');
}
console.log(JSON.stringify(histories));
