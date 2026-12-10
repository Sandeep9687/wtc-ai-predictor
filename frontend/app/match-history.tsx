"use client";
import { useState } from "react";
import { NAMES,TeamName } from "./prediction-tools";

export type RecordStats={played:number;wins:number;losses:number;draws:number;ties:number;win_pct:number|null};
export type Innings={team:string;runs:number;wickets:number;declared?:boolean};
export type ArchiveMatch={id:string;cycle:string;teams:string[];host:string|null;neutral:boolean;start_date:string;end_date:string;venue:string|null;city:string|null;winner:string|null;result:string;result_description:string;innings:Innings[]};
export type History={cycles:string[];ready:boolean;coverage:Record<string,{available:number;listed:number}>;overall:Record<string,RecordStats>;at_home:Record<string,RecordStats>;away:Record<string,RecordStats>;neutral:Record<string,RecordStats>;matches:ArchiveMatch[]};
const COLORS:Record<string,string>={IND:"bg-blue-600",AUS:"bg-amber-600",ENG:"bg-red-700",NZ:"bg-slate-900",SA:"bg-green-800",PAK:"bg-green-700",SL:"bg-blue-800",WI:"bg-rose-900",BAN:"bg-teal-700"};

export function formatDate(value:string){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return value||"Date unavailable";
  const d=new Date(value+"T00:00:00Z");
  return Number.isNaN(d.getTime())?value:d.toLocaleDateString("en-GB",{weekday:"short",day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
}
export function formatScore(runs:number,wickets:number,declared=false){
  return wickets===10?String(runs):runs+"/"+wickets+(declared?"d":"");
}
export function TeamScore({innings,code}:{innings:Innings[];code:string}){
  const own=innings.filter(i=>i.team===code);
  return <span>{own.length?own.map(i=>formatScore(i.runs,i.wickets,i.declared)).join(" & "):"Score unavailable"}</span>;
}
export function HistoricalCard({m,home,away}:{m:ArchiveMatch;home:string;away:string}){
  const left=m.host||home;
  const right=m.teams.find(c=>c!==left)||away;
  const venue=m.venue||"Venue unavailable";
  const location=m.city&&!venue.toLowerCase().includes(m.city.toLowerCase())?venue+", "+m.city:venue;
  const label=m.result==="draw"?"Draw":m.result==="tie"?"Tie":m.winner===left?"Def":m.winner===right?"Def by":"Result";
  return <article className="bg-white border border-slate-200 rounded overflow-hidden">
    <p className="text-center text-[11px] text-slate-600 px-2 py-1.5">{formatDate(m.start_date)} · {location}</p>
    <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] gap-1">
      {[left,right].map((c,i)=><div key={c} className={"min-w-0 p-2 text-center text-white "+(m.winner===c?COLORS[c]||"bg-slate-700":"bg-slate-400")+" "+(i===1?"col-start-3 row-start-1":"col-start-1 row-start-1")}><div className="font-bold text-xs break-words"><TeamName code={c}/></div><div className="text-sm font-bold mt-1"><TeamScore code={c} innings={m.innings}/></div></div>)}
      <div className="col-start-2 row-start-1 bg-slate-100 flex items-center justify-center px-2 text-[11px] font-semibold">{label}</div>
    </div>
    <p className="text-center text-[10px] py-1 px-2 text-slate-600">{m.neutral?"Neutral final":m.host?NAMES[m.host]+" home":"Host not confirmed"} · {m.result_description}</p>
  </article>;
}

function Stats({r}:{r:RecordStats|undefined}){
  if(!r)return <span>Unavailable</span>;
  return <span>{r.played} · {r.wins}W {r.losses}L {r.draws}D{r.ties?" "+r.ties+"T":""}</span>;
}
export function HistoricalHeadToHead({history,home,away}:{history?:History;home:string;away:string}){
  const [filter,setFilter]=useState("all");
  const [cycle,setCycle]=useState("all");
  if(!history?.ready)return <div className="border-t pt-2"><h4 className="font-bold text-slate-800">Head-to-head · last three completed WTC cycles</h4><p className="text-[11px] text-slate-500">Historical match archive has not been imported yet.</p></div>;
  const games=history.matches.filter(m=>(cycle==="all"||m.cycle===cycle)&&(filter==="all"||(filter==="home"&&m.host===home)||(filter==="away"&&m.host===away)||(filter==="neutral"&&m.neutral)));
  return <div className="border-t pt-2 space-y-2">
    <h4 className="font-bold text-slate-800">Head-to-head · last three completed WTC cycles</h4>
    <p className="text-[10px] text-slate-500">2019–21, 2021–23, 2023–25 · WTC matches in the available archive only. Current cycle excluded.</p>
    <div className="overflow-x-auto"><table className="w-full text-[11px] text-left"><thead><tr><th>Record</th><th><TeamName code={home}/></th><th><TeamName code={away}/></th></tr></thead><tbody>{(["overall","at_home","away","neutral"] as const).map(k=><tr key={k} className="border-t"><td className="py-1">{k==="at_home"?"At home":k==="away"?"Away":k==="neutral"?"Neutral":"Overall"}</td><td><Stats r={history[k][home]}/></td><td><Stats r={history[k][away]}/></td></tr>)}</tbody></table></div>
    <div className="flex flex-wrap gap-2">
      <select aria-label="WTC cycle" value={cycle} onChange={e=>setCycle(e.target.value)} className="border rounded p-1.5 bg-white"><option value="all">All three cycles</option>{history.cycles.map(c=><option key={c}>{c}</option>)}</select>
      <select aria-label="Host filter" value={filter} onChange={e=>setFilter(e.target.value)} className="border rounded p-1.5 bg-white"><option value="all">All venues</option><option value="home">{NAMES[home]} home</option><option value="away">{NAMES[away]} home</option><option value="neutral">Neutral</option></select>
    </div>
    <p className="text-[10px] text-slate-500">{games.length} recorded matches · newest first</p>
    {!games.length?<p>No matching recorded Tests.</p>:<div className="space-y-2">{games.map(m=><HistoricalCard key={m.id} m={m} home={home} away={away}/>)}</div>}
    <p className="text-[10px] text-slate-500">Archive coverage: {Object.entries(history.coverage).map(([c,v])=>c+": "+v.available+"/"+v.listed).join(" · ")}. <a className="underline" href="https://cricsheet.org/downloads/" target="_blank" rel="noreferrer">Cricsheet</a> · <a className="underline" href="https://en.wikipedia.org/wiki/World_Test_Championship" target="_blank" rel="noreferrer">WTC membership references</a>. Scores use runs/wickets; d = declared.</p>
  </div>;
}
