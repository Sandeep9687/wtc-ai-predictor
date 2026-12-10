"use client";
export type Innings={team:string;runs:number;wickets:number|null;declared?:boolean};
export function formatDate(value:string){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return value||"Date unavailable";
  const d=new Date(value+"T00:00:00Z");
  return Number.isNaN(d.getTime())?value:d.toLocaleDateString("en-GB",{weekday:"short",day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
}
export function formatScore(runs:number,wickets:number|null,declared=false){
  return wickets===10||wickets===null?String(runs):runs+"/"+wickets+(declared?"d":"");
}
export function TeamScore({innings,code}:{innings:Innings[];code:string}){
  const own=innings.filter(i=>i.team===code);
  return <span>{own.length?own.map(i=>formatScore(i.runs,i.wickets,i.declared)).join(" & "):"Score unavailable"}</span>;
}
