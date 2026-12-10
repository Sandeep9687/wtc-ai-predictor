import unittest
from backend.refresh_match_archive import MatchIndex, innings_summary, match_id
from backend.match_archive import head_to_head, enrich_completed

class TestMatchArchive(unittest.TestCase):
    def test_membership(self):
        p=MatchIndex()
        p.feed('<h2>League stage</h2><h4>Ashes (England v Australia)</h4><a href="https://www.espncricinfo.com/ci/engine/match/1152846.html">Scorecard</a><h2>Final</h2><a href="https://www.espncricinfo.com/series/final-1234567/full-scorecard">Scorecard</a><h2>References</h2><a href="https://www.espncricinfo.com/ci/engine/match/5555555.html">Scorecard</a>')
        self.assertEqual(p.matches,{"1152846":{"host":"ENG","neutral":False},"1234567":{"host":None,"neutral":True}})
    def test_innings(self):
        x=innings_summary({"team":"India","declared":True,"penalty_runs":{"pre":5},"overs":[{"deliveries":[{"runs":{"total":4},"wickets":[{"kind":"retired hurt"}]},{"runs":{"total":1},"wickets":[{"kind":"run out"}]}]}]})
        self.assertEqual(x,{"team":"IND","runs":10,"wickets":1,"declared":True})
    def row(self, **kwargs):
        return dict(id="a",cycle="2023-25",teams=["IND","AUS"],host="IND",neutral=False,
                    start_date="2024-11-01",winner="IND",result="win",match_number=1,innings=[],**kwargs)
    def test_home_away(self):
        a=self.row()
        b={**a,"id":"b","host":"AUS","winner":"AUS"}
        c={**a,"id":"c","host":None,"neutral":True,"result":"draw","winner":None}
        d={**a,"id":"d","cycle":"2025-27"}
        result=head_to_head({"home_team":"IND","away_team":"AUS"},{"matches":[a,b,c,d]})
        self.assertEqual(result["overall"]["IND"]["played"],3)
        self.assertEqual(result["at_home"]["IND"]["wins"],1)
        self.assertEqual(result["away"]["IND"]["losses"],1)
        self.assertEqual(result["neutral"]["IND"]["draws"],1)
    def test_enrichment_no_result_override(self):
        m={**self.row(),"cycle":"2025-27","start_date":"2026-11-01"}
        f={"match_id":"m_1","home_team":"IND","away_team":"AUS","start_date":"Nov 2026","status":"completed","outcome":"HOME_WIN"}
        enrich_completed([f],{"matches":[m]})
        self.assertEqual(f["scorecard"],m)
        wrong={k:v for k,v in f.items() if k!="scorecard"}
        wrong["outcome"]="AWAY_WIN"
        enrich_completed([wrong],{"matches":[m]})
        self.assertNotIn("scorecard",wrong)
        self.assertEqual(wrong["outcome"],"AWAY_WIN")
