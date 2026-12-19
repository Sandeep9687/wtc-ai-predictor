"use client";

import React, { useEffect, useState } from "react";
import { Sparkles, BrainCircuit, ChevronDown, ChevronUp, RotateCcw, Share2 } from "lucide-react";
import { TeamFlag, TeamName, NAMES, QualificationOdds, PctRanges, ScenarioExplorer, MatchImpact, Ranges, Picks } from "./prediction-tools";


interface Standing {
  rank: number;
  code: string;
  name: string;
  matches: number;
  wins: number;
  losses: number;
  draws: number;
  penalty_points: number;
  points: number;
  pct: number;
  top2_prob: number;
}

interface MatchRecord {
  played: number; wins: number; losses: number; draws: number; ties: number; win_pct: number | null;
}
interface MatchInsight {
  venue: string | null;
  archive_as_of: string | null;
  teams: { code: string; recent: { result: "W" | "L" | "D" | "T"; date: string; opponent: string }[];
    form: MatchRecord; ground: MatchRecord | null; ground_scope: string | null }[];
}

interface Fixture {
  match_id: string;
  series_name: string;
  home_team: string;
  away_team: string;
  venue: string;
  start_date: string;
  status: "completed" | "upcoming" | "live";
  result_description?: string;

  outcome: string | null;
  prob_home_win: number;
  prob_draw: number;
  prob_away_win: number;
  home_advantage_pp?: number;
  insights?: string[];
  match_insights?: MatchInsight;
}

const TEAM_COLORS: Record<string, string> = {
  IND: "bg-[#0078FF] text-white",
  AUS: "bg-[#FFCD00] text-black",
  ENG: "bg-[#CE1124] text-white",
  NZ: "bg-[#000000] text-white",
  SA: "bg-[#007A4D] text-white",
  PAK: "bg-[#006629] text-white",
  SL: "bg-[#0033A0] text-white",
  WI: "bg-[#7B0028] text-white",
  BAN: "bg-[#006A4E] text-white",
};

const FORM_COLORS = {
  W: "bg-emerald-100 text-emerald-800", L: "bg-red-100 text-red-800",
  D: "bg-slate-200 text-slate-700", T: "bg-amber-100 text-amber-800",
};

function RecordLine({ r }: { r: MatchRecord }) {
  return <span>{r.played} played · {r.wins} W · {r.losses} L · {r.draws} D{r.ties ? " · " + r.ties + " T" : ""}{r.win_pct !== null ? " · " + r.win_pct.toFixed(1) + "% wins" : ""}</span>;
}

function formatDate(value:string){
  const months=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const iso=/^(\d{4})-(0[1-9]|1[0-2])(?:-\d{2})?$/.exec(value);
  if(iso)return months[Number(iso[2])-1]+" "+iso[1];
  const words=/^([A-Za-z]+)\s+(\d{4})$/.exec(value);
  if(words){
    const month=months.find(m=>m.toLowerCase()===words[1].slice(0,3).toLowerCase());
    if(month)return month+" "+words[2];
  }
  return value||"Date unavailable";
}

function InsightsPanel({ f }: { f: Fixture }) {
  const info = f.match_insights;
  if (!info) return <p>Match statistics unavailable.</p>;
  return <div className="space-y-3">
    <div>
      <h4 className="font-bold text-slate-800">Recent form · last 5 recorded WTC Tests</h4>
      <p className="text-[10px] text-slate-500">Most recent first · completed results only</p>
      <div className="grid grid-cols-2 gap-2 mt-2">
        {info.teams.map(t => <div key={t.code} className="bg-white border rounded p-2">
          <p className="font-bold text-slate-800">{t.code}</p>
          <div className="flex flex-wrap gap-1 mt-1">
            {t.recent.map((r, i) => <span key={i} title={formatDate(r.date) + " vs " + r.opponent} className={"rounded px-1.5 py-1 text-center font-bold " + FORM_COLORS[r.result]}>
              {r.result}<span className="block text-[9px] font-normal">{r.opponent}</span>
            </span>)}
            {!t.recent.length && <span>No recorded results</span>}
          </div>
          <p className="mt-2 text-[11px]"><RecordLine r={t.form}/></p>
        </div>)}
      </div>
    </div>
    <div>
      <h4 className="font-bold text-slate-800">Ground record {info.venue ? "· " + info.venue : ""}</h4>
      {!info.venue ? <p>Venue not confirmed.</p> : <div className="grid grid-cols-2 gap-2 mt-2">
        {info.teams.map(t => <div key={t.code} className="bg-white border rounded p-2">
          <p className="font-bold">{t.code}</p>
          {t.ground ? <><p className="mt-1"><RecordLine r={t.ground}/></p><p className="text-[10px] text-slate-500">{t.ground_scope}</p></> : <p>No record in available data.</p>}
        </div>)}
      </div>}
      {info.venue && <p className="mt-1 text-[10px] text-slate-500">{info.archive_as_of ? <>Historical sample through {info.archive_as_of} · <a href="https://cricsheet.org/downloads/" target="_blank" rel="noreferrer" className="underline">Cricsheet (ODC-BY)</a>. Not all-time coverage.</> : "Historical archive not yet imported; available WTC records only."}</p>}
    </div>
    <p className="text-[10px] text-slate-500">W = win, L = loss, D = draw, T = tie. Records are descriptive, not guarantees.</p>
  </div>;
}

export default function WtcPredictorPage() {
  const [standings, setStandings] = useState<Standing[]>([]);
  const [baselineRanks, setBaselineRanks] = useState<Record<string, number>>({});
  const [fixtures, setFixtures] = useState<Fixture[]>([]);
  const [userPicks, setUserPicks] = useState<Record<string, string>>({});
  const [expandedInsights, setExpandedInsights] = useState<Record<string, boolean>>({});

  const [error, setError] = useState("");
  const [lastRefresh, setLastRefresh] = useState("");
  const [ranges,setRanges]=useState<Ranges>({});
  const [showStandings, setShowStandings] = useState(false);
  const [teamFilter,setTeamFilter]=useState("ALL");
  const [statusFilter,setStatusFilter]=useState("all");
  const [shareMessage,setShareMessage]=useState("");
  const [shareLink,setShareLink]=useState("");
  const [ready,setReady]=useState(false);
  useEffect(()=>{
    try {
      const raw=new URLSearchParams(window.location.search).get("picks");
      if(raw&&raw.length<=12000){
        const parsed=JSON.parse(raw);
        if(parsed&&typeof parsed==="object"&&!Array.isArray(parsed))
          setUserPicks(Object.fromEntries(Object.entries(parsed).filter(([k,v])=>/^WTC\d{2}_[A-Z]+_[A-Z]+_\d+$/.test(k)&&typeof v==="string"&&["HOME_WIN","AWAY_WIN","DRAW","TIE"].includes(v))) as Picks);
      }
    } catch {setShareMessage("Invalid scenario link; showing baseline.");}
    setReady(true);
  },[]);
  const pending=fixtures.filter(f=>f.status!=="completed");
  const version=fixtures.map(f=>f.match_id+":"+f.status+":"+f.outcome).join("|");
  const visibleFixtures=fixtures.filter(f=>(teamFilter==="ALL"||[f.home_team,f.away_team].includes(teamFilter))&&(statusFilter==="all"||(statusFilter==="remaining"?f.status!=="completed":f.status===statusFilter)));
  const applyPicks=(p:Picks)=>setUserPicks(Object.fromEntries(Object.entries(p).filter(([id])=>pending.some(f=>f.match_id===id))));
  const autoPredict=()=>{
    const next={...userPicks};
    for(const f of pending){
      if(next[f.match_id])continue;
      const options:[string,number][]=[["HOME_WIN",f.prob_home_win],["DRAW",f.prob_draw],["AWAY_WIN",f.prob_away_win]];
      options.sort((a,b)=>b[1]-a[1]);next[f.match_id]=options[0][0];
    }
    applyPicks(next);
  };
  const share=async()=>{
    const url=new URL(window.location.href);
    if(Object.keys(userPicks).length)url.searchParams.set("picks",JSON.stringify(userPicks));else url.searchParams.delete("picks");
    setShareLink(url.toString());
    try{await navigator.clipboard.writeText(url.toString());setShareMessage("Scenario link copied.");}catch{setShareMessage("Copy the link below.");}
  };
  const reset=()=>{
    setUserPicks({});setShareLink("");setShareMessage("");
    const url=new URL(window.location.href);url.searchParams.delete("picks");window.history.replaceState(null,"",url.toString());
  };

  useEffect(() => {
    if (!ready) return;
    let active = true;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const res = await fetch("/api/wtc-state", { cache: "no-store", signal: controller.signal });
        if (!res.ok) throw new Error("Unable to load standings");
        const data = await res.json() as { standings: Standing[]; fixtures: Fixture[]; pct_ranges: Ranges };
        const eligible = new Set(data.fixtures.filter(f => f.status !== "completed").map(f => f.match_id));
        const picks = Object.fromEntries(Object.entries(userPicks).filter(([id]) => eligible.has(id)));
        let next = data.standings;
        let nextRanges = data.pct_ranges || {};
        if (Object.keys(picks).length) {
          const sim = await fetch("/api/simulate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ user_picks: picks, n_simulations: 2000 }),
            signal: controller.signal,
          });
          if (!sim.ok) throw new Error("Unable to simulate standings");
          const simulation=await sim.json();
          next=simulation.standings;
          nextRanges=simulation.pct_ranges || {};
        }
        if (!active) return;
        setFixtures(data.fixtures);
        setBaselineRanks(Object.fromEntries(data.standings.map(t => [t.code, t.rank])));
        setStandings(next);
        setRanges(nextRanges);
        if (Object.keys(picks).length !== Object.keys(userPicks).length) setUserPicks(picks);
        setError("");
        setLastRefresh(new Date().toLocaleTimeString());
      } catch {
        if (active) setError("Unable to refresh data. Retrying automatically.");
      } finally {
        if (active) timer = setTimeout(refresh, 300000);
      }
    };
    refresh();
    return () => { active = false; controller.abort(); clearTimeout(timer); };
  }, [userPicks, ready]);

  const handlePick = (matchId: string, outcome: string) => {
    setUserPicks(prev => { const next={...prev}; if(next[matchId]===outcome) delete next[matchId]; else next[matchId]=outcome; return next; });
  };

  const renderRankMovement = (team: Standing) => {
    const baseline = baselineRanks[team.code];
    if (!baseline || baseline === team.rank) return <span className="text-slate-300 text-[10px]">●</span>;
    const diff = baseline - team.rank;
    if (diff > 0) return <span className="text-green-500 font-bold text-xs flex items-center"><ChevronUp className="w-3 h-3 -mr-0.5"/>{diff}</span>;
    return <span className="text-red-500 font-bold text-xs flex items-center"><ChevronDown className="w-3 h-3 -mr-0.5"/>{Math.abs(diff)}</span>;
  };

  const getTeamColorClass = (team: string, role: "HOME" | "AWAY", f: Fixture, currentPick: string) => {
    const isCompleted = f.status === "completed";
    const isActive = (isCompleted && f.outcome === `${role}_WIN`) || (!isCompleted && currentPick === `${role}_WIN`);
    return isActive ? TEAM_COLORS[team] || "bg-slate-800 text-white" : "bg-[#C4C4C4] text-white hover:bg-slate-400";
  };

  const getMiddleText = (f: Fixture) => {
    if (f.status !== "completed") return "Draw";
    if (f.outcome === "TIE") return "Tie";
    if (f.outcome === "HOME_WIN") return "Def";
    if (f.outcome === "AWAY_WIN") return "Def By";
    return "Draw";
  };

  return (
    <div className="max-w-[1500px] mx-auto px-2 py-2 sm:px-4 lg:py-3 bg-slate-50 min-h-screen lg:h-dvh lg:min-h-[540px] lg:flex lg:flex-col lg:overflow-hidden [&_select]:text-base lg:[&_select]:text-xs">
      <header className="shrink-0 mb-3 rounded-xl border border-slate-200 bg-white shadow-sm px-3 py-2 lg:px-4 lg:py-3">
        <div className="grid grid-cols-[1fr_auto] items-center gap-2 lg:grid-cols-[auto_1fr_auto]">
          <h1 className="font-extrabold text-[#1a237e] text-base sm:text-xl lg:text-[22px] tracking-tight">WTC 2025–2027 Predictor</h1>
          <div className="col-span-2 row-start-2 lg:col-span-1 lg:row-start-1 lg:col-start-2 flex justify-center gap-1.5 sm:gap-2">
            <button disabled={!pending.some(f=>!userPicks[f.match_id])} onClick={autoPredict} className="flex flex-auto sm:flex-none justify-center gap-1.5 items-center rounded-lg bg-[#1a237e] text-white px-2 sm:px-4 min-h-11 lg:min-h-9 text-xs font-bold disabled:opacity-40"><Sparkles className="w-4 h-4"/> AI Auto Predict</button>
            <button onClick={reset} aria-label="Reset all" className="flex flex-auto sm:flex-none justify-center gap-1 items-center rounded-lg border px-2 sm:px-3 min-h-11 lg:min-h-9 text-xs font-semibold"><RotateCcw className="w-4 h-4"/> Reset<span className="hidden sm:inline">All</span></button>
            <button onClick={share} aria-label="Share scenario" className="flex flex-auto sm:flex-none justify-center gap-1 items-center rounded-lg border px-2 sm:px-3 min-h-11 lg:min-h-9 text-xs font-semibold"><Share2 className="w-4 h-4"/> Share<span className="hidden sm:inline">Scenario</span></button>
          </div>
          <a href="https://t.me/CricDecoded" target="_blank" rel="noopener noreferrer" aria-label="Join CricDecoded on Telegram"
            className="inline-flex items-center justify-center min-h-11 lg:min-h-9 rounded-lg bg-sky-50 px-2 sm:px-3 text-xs font-semibold text-sky-800 hover:bg-sky-100">
            <span className="hidden sm:inline mr-1">Join CricDecoded on</span>Telegram ↗
          </a>
        </div>
        <div className="mt-2 flex flex-wrap justify-between items-center gap-x-3 gap-y-1 text-xs text-slate-600">
          <span className="tabular-nums"><b>{fixtures.length-pending.length}</b> completed · <b>{pending.length}</b> remaining · <b className="text-indigo-800">{Object.keys(userPicks).length}</b> selected</span>
          <span className="text-[11px]">{lastRefresh ? "Last checked " + lastRefresh : "Loading standings…"} · Result sync scheduled hourly</span>
          <details className="text-xs">
            <summary className="cursor-pointer font-semibold text-indigo-800 py-1">How to pick</summary>
            <p className="max-w-sm">Auto Predict fills only unselected matches with their most likely model outcome. Select an outcome again to undo it.</p>
          </details>
        </div>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        {shareMessage&&<p role="status" className="text-xs mt-2">{shareMessage}</p>}
        {shareLink&&<input aria-label="Scenario link" readOnly value={shareLink} onFocus={e=>e.target.select()} className="border rounded p-2 text-base lg:text-xs w-full mt-1"/>}
      </header>

      <nav aria-label="Predictor views" className="sticky top-0 z-20 flex rounded-xl bg-slate-200 p-1 mb-2 lg:hidden">
        {["Matches", "Standings"].map((label, index) => (
          <button key={label} aria-pressed={showStandings === (index === 1)} onClick={() => {
            setShowStandings(index === 1);
            window.scrollTo(0, 0);
          }} className="flex-1 rounded-lg text-sm font-semibold text-slate-600 min-h-11 aria-pressed:bg-white aria-pressed:text-indigo-900 aria-pressed:shadow-sm">{label}</button>
        ))}
      </nav>
      <div className="flex flex-col lg:flex-row gap-4 items-start lg:items-stretch lg:flex-1 lg:min-h-0">
        
        {/* Left Column: Match List */}
        <div role="region" aria-label="Match schedule" tabIndex={0} className={`${showStandings ? "hidden" : "flex"} lg:flex w-full lg:flex-[6] min-w-0 flex-col gap-3 lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain lg:pr-2 lg:scrollbar-stable focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500`}>
          <div className="bg-white border rounded-lg p-2 grid grid-cols-2 sm:flex sm:flex-wrap gap-2 items-center text-xs [&_label]:min-w-0 shrink-0 lg:sticky lg:top-0 lg:z-10">
            <label>Team <select value={teamFilter} onChange={e=>setTeamFilter(e.target.value)} className="block sm:inline-block w-full sm:w-auto border rounded-lg p-2 sm:ml-1 min-h-11 lg:min-h-9 bg-white"><option value="ALL">All teams</option>{Object.entries(NAMES).map(([c,n])=><option key={c} value={c}>{n}</option>)}</select></label>
            <label>Status <select value={statusFilter} onChange={e=>setStatusFilter(e.target.value)} className="block sm:inline-block w-full sm:w-auto border rounded-lg p-2 sm:ml-1 min-h-11 lg:min-h-9 bg-white"><option value="all">All matches</option><option value="remaining">Remaining</option><option value="completed">Completed</option><option value="live">Live</option></select></label>
            <span className="col-span-2 sm:ml-auto text-slate-500">{visibleFixtures.length} matches</span>
          </div>
          {!visibleFixtures.length&&fixtures.length>0&&<p className="text-sm text-slate-500">No matching fixtures.</p>}
          {visibleFixtures.map((f) => {
            const isCompleted = f.status === "completed";
            const currentPick = userPicks[f.match_id];


            return (
              <div key={f.match_id} className="bg-white border-b border-slate-200 py-3 shadow-sm rounded-lg shrink-0">
                
                <div className="text-center mb-2 px-1">
                  <h3 className="flex items-center justify-center gap-1.5 font-bold text-sm sm:text-base text-slate-800 max-[420px]:[&_img]:hidden"><TeamName code={f.home_team}/> <span className="font-normal text-slate-500">vs</span> <TeamName code={f.away_team}/></h3>
                  <p className="text-xs text-slate-500">{formatDate(f.start_date)} · {f.venue}</p>
                  {f.status === "live" && <p className="font-bold text-xs text-red-600">LIVE · hourly snapshot</p>}

                </div>
                
                <div className="flex min-h-12 mx-auto max-w-[94%] md:max-w-xl rounded overflow-hidden">
                  <button 
                    disabled={isCompleted}
                    onClick={() => !isCompleted && handlePick(f.match_id, "HOME_WIN")}
                    className={`flex-1 min-w-0 py-2 flex flex-col justify-center items-center font-bold transition-colors ${getTeamColorClass(f.home_team, "HOME", f, currentPick)}`}
                  >
                    <span className="text-xs sm:text-sm leading-tight px-1 break-words max-w-full">{NAMES[f.home_team]}</span>

                  </button>

                  <button 
                    disabled={isCompleted}
                    onClick={() => !isCompleted && handlePick(f.match_id, "DRAW")}
                    className={`w-14 sm:w-20 flex items-center justify-center font-semibold text-sm transition-colors ${
                      (isCompleted && f.outcome === "DRAW") || (!isCompleted && currentPick === "DRAW")
                      ? "bg-slate-500 text-white" : "bg-[#f4f4f4] text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    {getMiddleText(f)}
                  </button>

                  <button 
                    disabled={isCompleted}
                    onClick={() => !isCompleted && handlePick(f.match_id, "AWAY_WIN")}
                    className={`flex-1 min-w-0 py-2 flex flex-col justify-center items-center font-bold transition-colors ${getTeamColorClass(f.away_team, "AWAY", f, currentPick)}`}
                  >
                    <span className="text-xs sm:text-sm leading-tight px-1 break-words max-w-full">{NAMES[f.away_team]}</span>

                  </button>
                </div>

                {!isCompleted && <div className="flex justify-between items-center mt-3 max-w-[94%] md:max-w-xl mx-auto px-1">
                  {!isCompleted && <span className="text-xs text-slate-500">{f.status === "live" ? "In progress" : "Upcoming"}</span>}

                  {!isCompleted && (
                    <button aria-expanded={!!expandedInsights[f.match_id]} onClick={() => setExpandedInsights(prev => ({...prev, [f.match_id]: !prev[f.match_id]}))} className="flex items-center gap-1 text-xs text-emerald-600 font-bold bg-emerald-50 px-2 min-h-11 lg:min-h-8 rounded">
                      <BrainCircuit className="w-3.5 h-3.5" /> AI Insights {expandedInsights[f.match_id] ? <ChevronUp className="w-3 h-3"/> : <ChevronDown className="w-3 h-3"/>}
                    </button>
                  )}
                </div>}

                {!isCompleted && expandedInsights[f.match_id] && (
                  <div className="max-w-[94%] md:max-w-xl mx-auto mt-2 bg-slate-50 border border-slate-200 p-3 rounded text-xs text-slate-600">
                    <InsightsPanel f={f}/>
                    <h4 className="font-bold mt-3 border-t pt-2">Adjusted model estimate</h4>
                    <div className="flex justify-between font-mono my-2 text-slate-500">
                      <span>{f.home_team}: {Math.round(f.prob_home_win*100)}%</span>
                      <span>Draw: {Math.round(f.prob_draw*100)}%</span>
                      <span>{f.away_team}: {Math.round(f.prob_away_win*100)}%</span>
                    </div>
                    <p className="text-[10px] text-slate-500">{(f.home_advantage_pp || 0) > 0 ? "Home advantage: +" + f.home_advantage_pp + " percentage points to " + NAMES[f.home_team] + " win probability, taken from away-win probability. " : ""}Precomputed model with a configurable home-bonus heuristic; not independently calibrated.</p>
                    <MatchImpact matchId={f.match_id} picks={userPicks} version={version} home={f.home_team} away={f.away_team}/>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Right Column: Sticky Table */}
        <div role="region" aria-label="Standings and qualification analytics" tabIndex={0} className={`${showStandings ? "flex" : "hidden"} lg:flex w-full lg:flex-[5] min-w-0 flex-col gap-4 lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain lg:pr-2 lg:scrollbar-stable focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500`}>
          <div className="bg-white border border-slate-200 shadow-sm rounded-lg overflow-hidden shrink-0">
            <div className="p-3 border-b border-slate-200">
              <h2 className="font-extrabold text-base text-[#1a237e] tracking-tight">WTC standings</h2>
              <p className="text-[11px] text-slate-500 mt-1">
                The table will change automatically based on your predictions. Completed results are locked when CricketData synchronization succeeds.
              </p>
            </div>
            
            <div className="overflow-x-auto"><table className="w-full text-left text-xs sm:text-[13px] tabular-nums whitespace-nowrap max-[520px]:[&_img]:hidden">
              <thead className="bg-white">
                <tr className="border-b-2 border-emerald-500">
                  <th className="py-2 px-1 sm:px-2 text-slate-500 font-bold text-[10px] uppercase text-center w-8">Pos</th>
                  <th className="py-2 px-0 w-4"></th>
                  <th className="py-2 px-1 sm:px-2 text-slate-500 font-bold text-[10px] uppercase">Team</th>
                  <th className="py-2 px-1 sm:px-2 text-slate-800 font-bold text-[10px] uppercase text-center">PCT</th>
                  <th className="py-2 px-1 sm:px-2 text-slate-500 font-bold text-[10px] uppercase text-center" aria-label="Played"><span className="sm:hidden">P</span><span className="hidden sm:inline">Played</span></th>
                  <th className="py-2 px-1 sm:px-2 text-slate-500 font-bold text-[10px] uppercase text-center" aria-label="Won"><span className="sm:hidden">W</span><span className="hidden sm:inline">Won</span></th>
                  <th className="py-2 px-1 sm:px-2 text-slate-500 font-bold text-[10px] uppercase text-center" aria-label="Draw"><span className="sm:hidden">D</span><span className="hidden sm:inline">Draw</span></th>
                  <th className="py-2 px-1 sm:px-2 text-slate-500 font-bold text-[10px] uppercase text-center" aria-label="Lost"><span className="sm:hidden">L</span><span className="hidden sm:inline">Lost</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {standings.map((team) => (
                  <tr key={team.code} className="hover:bg-slate-50">
                    <td className="py-2.5 px-1 sm:px-2 font-bold text-slate-800 text-center">{team.rank}</td>
                    <td className="py-2.5 px-1 sm:px-2 text-center">{renderRankMovement(team)}</td>
                    <td className="py-2.5 px-1 sm:px-2 font-bold text-[#1a237e]"><span className="sm:hidden lg:inline xl:hidden" aria-label={team.name}>{team.code}</span><span className="hidden sm:inline lg:hidden xl:inline"><TeamName code={team.code} name={team.name}/></span></td>
                    <td className="py-2.5 px-1 sm:px-2 text-center font-extrabold text-[#1a237e] text-[13px]">{team.pct.toFixed(2)}</td>
                    <td className="py-2.5 px-1 sm:px-2 text-center font-bold text-[#1a237e]">{team.matches}</td>
                    <td className="py-2.5 px-1 sm:px-2 text-center font-bold text-[#1a237e]">{team.wins}</td>
                    <td className="py-2.5 px-1 sm:px-2 text-center font-bold text-[#1a237e]">{team.draws}</td>
                    <td className="py-2.5 px-1 sm:px-2 text-center font-bold text-[#1a237e]">{team.losses}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </div>
          <QualificationOdds standings={standings}/>
          <ScenarioExplorer picks={userPicks} version={version} onApply={applyPicks}/>
          <PctRanges ranges={ranges}/>
        </div>

      </div>
    </div>
  );
}