"use client";
import { useEffect,useState } from "react";
import { Trophy,ChevronDown,TrendingUp } from "lucide-react";
const FLAG_URLS: Record<string,string> = {
  AUS:"https://flagcdn.com/w80/au.png",
  BAN:"https://flagcdn.com/w80/bd.png",
  ENG:"https://flagcdn.com/w80/gb-eng.png",
  IND:"https://flagcdn.com/w80/in.png",
  NZ:"https://flagcdn.com/w80/nz.png",
  PAK:"https://flagcdn.com/w80/pk.png",
  SA:"https://flagcdn.com/w80/za.png",
  SL:"https://flagcdn.com/w80/lk.png",
  WI:"https://static.cricbuzz.com/a/img/v1/i1/c776191/i.jpg"
};
export const NAMES:Record<string,string>={AUS:"Australia",BAN:"Bangladesh",ENG:"England",IND:"India",NZ:"New Zealand",PAK:"Pakistan",SA:"South Africa",SL:"Sri Lanka",WI:"West Indies"};
export function TeamFlag({code}:{code:string}){
  const src=FLAG_URLS[code];
  if(!src)return null;
  return <img src={src} alt="" title={NAMES[code]+" flag"} width={24} height={16} className="inline-block align-middle w-6 h-4 object-contain shrink-0 rounded-sm" onError={e=>{if(code==="WI"&&!e.currentTarget.dataset.fallback){e.currentTarget.dataset.fallback="1";e.currentTarget.src="https://commons.wikimedia.org/wiki/Special:FilePath/WestIndiesCricketFlagPre1999.svg";}else e.currentTarget.style.visibility="hidden";}}/>;
}
export function TeamName({code,name}:{code:string;name?:string}){
  return <span className="inline-flex items-center gap-1.5"><TeamFlag code={code}/><span>{name||NAMES[code]||code}</span></span>;
}
export type Picks=Record<string,string>;
type Range={min_pct:number;max_pct:number;current_pct:number;remaining:number};
export type Ranges=Record<string,Range>;
type Odds={code:string;name:string;top2_prob:number};
type Scenario={samples:number;team_remaining:number;range:Range;best_rank_found:number;worst_rank_found:number;minimum_wins_found:number|null;example:null|{picks:Picks;rank:number;pct:number;finalists:string[];matches:{match_id:string;home_team:string;away_team:string;date:string;outcome:string}[]}};
type Impact=Record<string,{if_win:number;if_draw:number;if_loss:number;swing:number}>;
const clamp=(n:number)=>Math.min(100,Math.max(0,n));
const panel="bg-white border border-slate-200 rounded-lg shadow-sm p-4";
function Bar({value}:{value:number}){return <div className="h-2 lg:h-1 bg-slate-100 rounded-full overflow-hidden"><div className="h-full bg-emerald-500 rounded-full" style={{width:clamp(value)+"%"}}/></div>;}
export function QualificationOdds({standings}:{standings:Odds[]}){
  if(!standings.length)return null;
  return (
    <section className={panel+" lg:px-3 lg:py-1.5"}>
      <div className="lg:flex lg:items-center lg:justify-between">
        <h2 className="flex gap-2 items-center text-lg lg:text-sm font-extrabold text-[#1a237e]">
          <Trophy className="w-5 h-5 lg:w-4 lg:h-4 text-amber-500"/> Road to the final
        </h2>
        <p className="text-[11px] text-slate-500">Estimated top-two chances with your picks</p>
      </div>
      <div className="grid gap-2 mt-3 lg:grid-cols-3 lg:gap-x-4 lg:gap-y-1 lg:mt-1 lg:[&_img]:w-5 lg:[&_img]:h-3">
        {[...standings].sort((a,b)=>b.top2_prob-a.top2_prob).map(t=>(
          <div key={t.code}>
            <div className="flex justify-between text-xs mb-1 lg:mb-0.5 tabular-nums">
              <strong className="inline-flex gap-1.5 items-center" title={t.name}><TeamFlag code={t.code}/><span className="lg:hidden">{t.name}</span><span className="hidden lg:inline">{t.code}</span></strong>
              <strong>{t.top2_prob.toFixed(1)}%</strong>
            </div>
            <Bar value={t.top2_prob}/>
          </div>
        ))}
      </div>
      <p className="text-[10px] text-slate-500 mt-3 lg:mt-1">Model estimates only. Unselected Tests are simulated. Ranking ties may differ.</p>
    </section>
  );
}
export function PctRanges({ranges}:{ranges:Ranges}){
  if(!Object.keys(ranges).length)return null;
  return <details className={panel}><summary className="font-extrabold text-[#1a237e] cursor-pointer">Possible final PCT range</summary><p className="text-[11px] text-slate-500 my-2">All unselected Tests lost vs won for each team, with picks fixed and no new penalties.</p><div className="space-y-3">{Object.entries(ranges).sort((a,b)=>b[1].max_pct-a[1].max_pct).map(([c,r])=><div key={c}><div className="flex justify-between text-xs"><strong><TeamName code={c}/></strong><span>{r.min_pct.toFixed(2)}–{r.max_pct.toFixed(2)}%</span></div><div className="relative h-2 bg-slate-100 rounded-full mt-1"><div className="absolute h-2 bg-indigo-300 rounded-full" style={{left:clamp(r.min_pct)+"%",width:Math.max(0,clamp(r.max_pct)-clamp(r.min_pct))+"%"}}/><span className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 bg-indigo-700 rounded-full w-2.5 h-2.5" style={{left:clamp(r.current_pct)+"%"}} title={"Current PCT "+r.current_pct}/></div><p className="text-[10px] text-slate-500">{r.remaining} unselected · current {r.current_pct.toFixed(2)}%</p></div>)}</div></details>;
}
function useScenario<T>(url:string,picks:Picks,version:string,open:boolean){
  const key=url+"|"+version+"|"+JSON.stringify(picks);
  const [state,setState]=useState<{key:string;data:T|null;error:string}>({key:"",data:null,error:""});
  useEffect(()=>{if(!open)return;const ctl=new AbortController();setState({key,data:null,error:""});fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({user_picks:picks}),signal:ctl.signal}).then(r=>{if(!r.ok)throw Error();return r.json();}).then(data=>{if(!ctl.signal.aborted)setState({key,data,error:""});}).catch(()=>{if(!ctl.signal.aborted)setState({key,data:null,error:"Calculation unavailable. Close and reopen to retry."});});return()=>ctl.abort();},[key,open,url,picks]);
  return state.key===key?state:{data:null,error:""};
}
export function ScenarioExplorer({picks,version,onApply}:{picks:Picks;version:string;onApply:(p:Picks)=>void}){
  const [team,setTeam]=useState("IND");const [open,setOpen]=useState(false);const {data,error}=useScenario<Scenario>("/api/qualification/"+team,picks,version,open);
  return <section className={panel}><button className="flex justify-between items-center w-full font-extrabold text-[#1a237e]" onClick={()=>setOpen(!open)} aria-expanded={open}>Can my team qualify?<ChevronDown className={"w-4 h-4 "+(open?"rotate-180":"")}/></button>{open&&<div className="space-y-3 mt-3 text-xs"><label className="block font-semibold">Choose team<select className="block w-full border rounded p-2 mt-1 bg-white" value={team} onChange={e=>setTeam(e.target.value)}>{Object.entries(NAMES).map(([c,n])=><option key={c} value={c}>{n}</option>)}</select></label>{error?<p role="alert" className="text-red-600">{error}</p>:!data?<p>Searching possible paths…</p>:<><div className="grid grid-cols-2 gap-2"><div className="bg-slate-50 p-2 rounded"><p>Maximum final PCT</p><strong className="text-lg">{data.range.max_pct.toFixed(2)}%</strong></div><div className="bg-slate-50 p-2 rounded"><p>Fewest extra wins found</p><strong className="text-lg">{data.minimum_wins_found===null?"—":data.minimum_wins_found+" / "+data.team_remaining}</strong></div></div><p>Best–worst rank observed: {data.best_rank_found}–{data.worst_rank_found}.</p>{data.example?<><p className="font-bold text-emerald-700">{NAMES[team]} qualifies in an example at #{data.example.rank}, {data.example.pct.toFixed(2)}% PCT.</p><p>Example finalists: {data.example.finalists.map(c=>NAMES[c]).join(" & ")}.</p><details className="border rounded p-2"><summary className="cursor-pointer font-semibold">View remaining results</summary><div className="max-h-64 overflow-auto divide-y mt-2">{data.example.matches.map(m=><div className="flex justify-between gap-2 py-1.5" key={m.match_id}><span>{NAMES[m.home_team]} vs {NAMES[m.away_team]}<small className="block text-slate-500">{m.date}</small></span><strong>{m.outcome==="HOME_WIN"?NAMES[m.home_team]+" win":m.outcome==="AWAY_WIN"?NAMES[m.away_team]+" win":"Draw"}</strong></div>)}</div></details><button className="bg-[#1a237e] text-white rounded p-2 w-full font-semibold" onClick={()=>onApply(data.example!.picks)}>Apply example to predictor</button></>:<p>No qualifying path found in the sample. This does not prove elimination.</p>}<p className="text-[10px] text-slate-500">{data.samples.toLocaleString()} sampled scenarios, not an exhaustive proof or a proven minimum. Picks fixed; no new penalties or unpicked ties.</p></>}</div>}</section>;
}
export function MatchImpact({matchId,picks,version,home,away}:{matchId:string;picks:Picks;version:string;home:string;away:string}){
  const [open,setOpen]=useState(false);const {data,error}=useScenario<{leverage:Impact}>("/api/leverage/"+encodeURIComponent(matchId),picks,version,open);
  return <div className="mt-3 border-t pt-2"><button aria-expanded={open} className="flex gap-1 items-center font-bold text-[#1a237e]" onClick={()=>setOpen(!open)}><TrendingUp className="w-4 h-4"/> Match importance {open?"−":"+"}</button>{open&&<div className="space-y-2 mt-2">{error?<p className="text-red-600">{error}</p>:!data?<p>Calculating impact…</p>:[home,away].map(c=>{const t=data.leverage[c];if(!t)return null;return <div key={c} className="bg-white rounded border p-2"><div className="flex justify-between"><strong><TeamName code={c}/></strong><strong>{Math.abs(t.swing).toFixed(1)} pp win/loss swing</strong></div>{([["Win",t.if_win],["Draw",t.if_draw],["Loss",t.if_loss]] as [string,number][]).map(([label,v])=><div key={label} className="mt-1"><div className="flex justify-between"><span>If {label.toLowerCase()}</span><span>{v.toFixed(1)}%</span></div><Bar value={v}/></div>)}</div>;})}<p className="text-[10px] text-slate-500">Estimated top-two chance under each result, keeping other selections fixed.</p></div>}</div>;
}
