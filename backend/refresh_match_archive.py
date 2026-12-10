"""Build historical WTC scorecards from Cricsheet; classify by published scorecard IDs."""
import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import quote
from urllib.request import Request, urlopen
import zipfile
from backend.match_archive import ARCHIVE, CYCLES
from backend.match_insights import TEAMS

URL = "https://cricsheet.org/downloads/tests_male_json.zip"
PAGES = {"2019-21": "2019–2021 World Test Championship",
         "2021-23": "2021–2023 World Test Championship",
         "2023-25": "2023–2025 World Test Championship"}
EXPECTED = {"2019-21": 61, "2021-23": 70, "2023-25": 70}
WINDOWS = {"2019-21": ("2019-08-01", "2021-06-23"),
           "2021-23": ("2021-08-04", "2023-06-11"),
           "2023-25": ("2023-06-16", "2025-06-14")}
TEAM_RE = "|".join(re.escape(t) for t in TEAMS)
PAIR_RE = re.compile(r"(" + TEAM_RE + r")\s+v(?:s\.?)?\s+(" + TEAM_RE + r")\b", re.I)
CODES = {k.lower(): v for k, v in TEAMS.items()}
DEAD_WICKETS = {"retired hurt", "retired not out", "absent hurt", "retired"}


def page_url(cycle):
    return "https://en.wikipedia.org/wiki/" + quote(PAGES[cycle].replace(" ", "_"))


def match_id(href):
    if "espncricinfo.com" not in href:
        return None
    old = re.search(r"/(?:engine/)?match/(\d+)(?:\.html|[/?#]|$)", href)
    modern = re.search(r"-(\d+)/(?:full-scorecard|live-cricket-score|match-report)", href)
    m = old or modern
    return m.group(1) if m else None


class MatchIndex(HTMLParser):
    """Only explicit Scorecard links within league stage/final; never date-guess WTC membership."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.section = None
        self.heading = None
        self.text = []
        self.host = None
        self.neutral = False
        self.anchor = None
        self.anchor_text = []
        self.matches = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("h2", "h3", "h4", "h5"):
            self.heading, self.text = tag, []
        if tag == "a":
            self.anchor, self.anchor_text = attrs.get("href", ""), []

    def handle_data(self, value):
        if self.heading:
            self.text.append(value)
        if self.anchor is not None:
            self.anchor_text.append(value)

    def handle_endtag(self, tag):
        if self.heading == tag:
            title = " ".join("".join(self.text).split())
            low = title.lower().removesuffix("[edit]").strip()
            if tag == "h2":
                if low.startswith("league stage"):
                    self.section, self.host, self.neutral = "league", None, False
                elif low == "final" or low.startswith("final "):
                    self.section, self.host, self.neutral = "final", None, True
                else:
                    self.section, self.host, self.neutral = None, None, False
            if self.section == "league" and tag in ("h3", "h4", "h5"):
                pair = PAIR_RE.search(title)
                if pair:
                    self.host = CODES[pair.group(1).lower()]
                elif tag == "h4":
                    self.host = None
            self.heading = None
        if tag == "a" and self.anchor is not None:
            label = " ".join("".join(self.anchor_text).split()).lower()
            mid = match_id(self.anchor)
            if self.section and mid and label == "scorecard":
                self.matches[mid] = {"host": self.host, "neutral": self.neutral}
            self.anchor = None


def get_index(cycle, path=None):
    parser = MatchIndex()
    if path:
        html = Path(path).read_text(encoding="utf-8")
    else:
        req = Request(page_url(cycle), headers={"User-Agent": "WTC-Predictor/1.0 (historical research; public scorecard identifiers)"})
        with urlopen(req, timeout=40) as r:
            html = r.read(8_000_000).decode("utf-8")
    parser.feed(html)
    found = len(parser.matches)
    # Refuse incomplete/misparsed membership lists. Archive ball-by-ball coverage
    # is assessed separately. Allow the first-cycle published total to vary by one.
    if abs(found - EXPECTED[cycle]) > 1:
        raise RuntimeError(f"{cycle}: found {found} scorecard IDs; expected about {EXPECTED[cycle]}. Check source HTML.")
    return parser.matches


def innings_summary(innings):
    if innings.get("super_over") or not innings.get("overs"):
        return None
    code = TEAMS.get(innings.get("team"))
    if not code:
        return None
    penalty = innings.get("penalty_runs") or {}
    runs = int(penalty.get("pre", 0)) + int(penalty.get("post", 0))
    wickets = 0
    for over in innings["overs"]:
        for delivery in over.get("deliveries", []):
            runs += int(delivery["runs"]["total"])
            wickets += sum(w.get("kind", "").lower() not in DEAD_WICKETS
                           for w in delivery.get("wickets", []))
    return {"team": code, "runs": runs, "wickets": wickets,
            "declared": bool(innings.get("declared"))}


def result_description(outcome):
    winner = outcome.get("winner")
    if not winner:
        return "Match drawn" if outcome.get("result") == "draw" else "Match tied"
    by = outcome.get("by") or {}
    if "innings" in by:
        return f"{winner} won by an innings and {by.get('runs', 0)} runs"
    if "runs" in by:
        return f"{winner} won by {by['runs']} runs"
    if "wickets" in by:
        return f"{winner} won by {by['wickets']} wickets"
    return f"{winner} won"


def build_archive(path, indexes):
    membership = {mid: (cycle, meta) for cycle, index in indexes.items() for mid, meta in index.items()}
    matches, seen = [], set()
    with zipfile.ZipFile(path) as z:
        for member in z.infolist():
            if not member.filename.endswith(".json") or member.file_size > 20_000_000:
                continue
            mid = Path(member.filename).stem
            if mid in seen:
                continue
            seen.add(mid)
            obj = json.loads(z.read(member))
            info = obj.get("info", {})
            if info.get("match_type") != "Test" or info.get("gender") != "male":
                continue
            teams = [TEAMS.get(t) for t in info.get("teams", [])]
            dates = info.get("dates") or []
            outcome = info.get("outcome") or {}
            winner = TEAMS.get(outcome.get("winner"))
            result = outcome.get("result") if not winner else "win"
            if len(teams) != 2 or None in teams or not dates or (winner not in teams and result not in ("draw", "tie")):
                continue
            start = min(dates)
            if mid in membership:
                cycle, meta = membership[mid]
                if not WINDOWS[cycle][0] <= start <= WINDOWS[cycle][1]:
                    continue
            elif start >= "2025-06-17":
                # Current-cycle archive only enriches already completed fixtures;
                # it does not assert that every contemporary Test is a WTC match.
                cycle, meta = "2025-27", {}
            else:
                continue
            host = meta.get("host")
            if host not in teams:
                host = None
            event = info.get("event") or {}
            number = event.get("match_number")
            score = [s for inn in obj.get("innings", []) if (s := innings_summary(inn)) is not None]
            matches.append({"id": mid, "cycle": cycle, "teams": teams, "host": host,
                            "neutral": bool(meta.get("neutral")), "match_number": number if isinstance(number, int) else None,
                            "start_date": start, "end_date": max(dates), "venue": info.get("venue"),
                            "city": info.get("city"), "winner": winner, "result": result,
                            "result_description": result_description(outcome), "innings": score})
    counts = Counter(m["cycle"] for m in matches)
    coverage = {c: {"listed": len(indexes[c]), "available": counts[c]} for c in CYCLES}
    return {"source": "Cricsheet (ODC-BY 1.0); WTC membership: Wikipedia scorecard links",
            "as_of": max((m["end_date"] for m in matches), default=None), "coverage": coverage,
            "matches": sorted(matches, key=lambda m: (m["start_date"], m["id"]), reverse=True)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, help="Optional previously downloaded Cricsheet ZIP")
    parser.add_argument("--index-dir", type=Path, help="Optional folder of saved 2019-21.html, 2021-23.html, 2023-25.html")
    args = parser.parse_args()
    indexes = {c: get_index(c, args.index_dir / (c + ".html") if args.index_dir else None) for c in CYCLES}
    if args.archive:
        result = build_archive(args.archive, indexes)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tests.zip"
            with urlopen(URL, timeout=90) as response, path.open("wb") as out:
                size = 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > 300_000_000:
                        raise RuntimeError("Archive unexpectedly large")
                    out.write(chunk)
            result = build_archive(path, indexes)
    if not result["as_of"] or any(v["available"] == 0 for v in result["coverage"].values()):
        raise RuntimeError("No historical coverage for one or more cycles; existing snapshot preserved")
    previous = json.loads(ARCHIVE.read_text()) if ARCHIVE.exists() else {}
    if previous.get("as_of") and previous["as_of"] > result["as_of"]:
        raise RuntimeError("Archive is older than stored snapshot")
    temp = ARCHIVE.with_suffix(".tmp")
    temp.write_text(json.dumps(result, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(ARCHIVE)
    print(json.dumps({"coverage": result["coverage"], "as_of": result["as_of"],
                      "current_cycle_records": sum(m["cycle"] == "2025-27" for m in result["matches"])}, indent=2))


if __name__ == "__main__":
    main()
