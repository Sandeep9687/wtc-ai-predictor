import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from backend import update_results as sync
from backend.refresh_ground_records import recover_results
from backend.live_results import overlay_results
from backend.match_insights import add_insights

F = {"match_id":"WTC27_AUS_NZ_2","home_team":"AUS","away_team":"NZ","start_date":"2026-12-17","venue":"Adelaide Oval","status":"upcoming","outcome":None}
M = {"id":"provider-test-2","name":"Australia vs New Zealand, 2nd Test","matchType":"test","teams":["Australia","New Zealand"],"date":"2026-12-17","venue":"Adelaide Oval, Adelaide","status":"Match drawn","matchEnded":True,"matchStarted":True}
NOW = datetime(2026,12,23,10,tzinfo=timezone.utc)

class RecoveryTests(unittest.TestCase):
    def test_targeted_series_even_outside_old_hours(self):
        calls = []
        def fake(key, endpoint, **params):
            calls.append(endpoint)
            if endpoint == "series":
                return {"data":[{"id":"series-1","name":"New Zealand tour of Australia, 2026-27","startdate":"2026-12-09","test":4}]}
            if endpoint == "series_info":
                return {"data":{"matchList":[M]}}
            return {"data":[]}
        ids, series = {}, {}
        with patch.object(sync, "request", side_effect=fake):
            result, _, _, _ = sync.synchronize("fake",[F],{},ids,series,now=NOW)
        self.assertEqual(calls[:2],["series","series_info"])
        self.assertEqual(result[F["match_id"]]["outcome"],"DRAW")
        self.assertEqual(series["WTC27_AUS_NZ"],"series-1")
        self.assertEqual(ids[F["match_id"]],M["id"])

    def test_ambiguous_series_validated_by_fixture(self):
        rows=[{"id":"s1","name":"New Zealand tour of Australia, 2026-27","test":4},
              {"id":"s2","name":"New Zealand tour of Australia, 2026-27","test":4}]
        def fake(key, endpoint, **params):
            if endpoint=="series":
                return {"data":rows}
            return {"data":{"matchList":[M] if params.get("id")=="s1" else []}}
        cache={}
        with patch.object(sync,"request",side_effect=fake):
            for variant in range(2):
                sync.discover_group("fake",[F],cache,{},NOW.date(),variant)
        self.assertEqual(cache["WTC27_AUS_NZ"],"s1")

    def test_explicit_test_name_when_type_missing(self):
        self.assertEqual(sync.identify({**M,"matchType":None},[F],{}),F)
        self.assertIsNone(sync.identify({**M,"matchType":"odi"},[F],{}))

    def test_exact_date_without_number(self):
        self.assertEqual(sync.identify({**M,"name":"Australia v New Zealand"},[F],{}),F)
        self.assertIsNone(sync.identify({**M,"date":"2026-12-19","name":"Australia v New Zealand"},[F],{}))

    def test_remember_identity_before_status(self):
        mapping={}
        sync.remember_match_ids([F],[{**M,"status":"","matchEnded":None}],mapping)
        self.assertEqual(mapping[F["match_id"]],M["id"])

    def test_archive_recovery_and_form(self):
        m={"teams":["AUS","NZ"],"start_date":F["start_date"],"venue":F["venue"],"winner":None,"result":"draw","archive_id":"123"}
        updates=recover_results([F],{},[m])
        future={**F,"match_id":"WTC27_AUS_NZ_3","start_date":"2026-12-26"}
        rows=overlay_results([dict(F),future],updates)
        result=add_insights(rows,{})[1]["match_insights"]
        self.assertEqual([t["recent"][0]["result"] for t in result["teams"]],["D","D"])
        self.assertEqual(updates[F["match_id"]]["result_source"],"Cricsheet")
        self.assertEqual(recover_results([F],updates,[{**m,"result":"win","winner":"NZ"}]),updates)
        self.assertEqual(recover_results([F],{},[{**m,"start_date":"2026-12-18"}]),{})

    def test_two_active_series_live_to_final_updates_form(self):
        other={"match_id":"WTC27_SA_ENG_1","home_team":"SA","away_team":"ENG","start_date":"2026-12-17","venue":"Wanderers Stadium","status":"upcoming","outcome":None}
        next_aus={**F,"match_id":"WTC27_AUS_NZ_3","start_date":"2026-12-26"}
        next_sa={**other,"match_id":"WTC27_SA_ENG_2","start_date":"2026-12-26"}
        sa_match={**M,"id":"provider-sa","name":"South Africa vs England, 1st Test","teams":["South Africa","England"],"venue":"The Wanderers Stadium","status":"England won by 5 wickets"}
        fixtures=[F,other,next_aus,next_sa]
        ids={F["match_id"]:M["id"],other["match_id"]:sa_match["id"]}
        cache={"WTC27_AUS_NZ":"aus-series","WTC27_SA_ENG":"sa-series"}
        before={k:{"provider_match_id":v,"status":"live","outcome":None,"start_date":"2026-12-17"} for k,v in ids.items()}
        calls=[]
        def fake(key,endpoint,**params):
            calls.append(endpoint)
            if endpoint=="series_info":
                m=M if params["id"]=="aus-series" else sa_match
                return {"data":{"matchList":[{**m,"status":"Day 5","matchEnded":False}]}}
            if endpoint=="match_info":
                return {"data":M if params["id"]==M["id"] else sa_match}
            return {"data":[]}
        with patch.object(sync,"request",side_effect=fake):
            updates,_,_,errors=sync.synchronize("fake",fixtures,before,ids,cache,now=NOW)
        self.assertEqual(errors,[])
        self.assertEqual(calls.count("match_info"),2)
        self.assertEqual(updates[F["match_id"]]["outcome"],"DRAW")
        self.assertEqual(updates[other["match_id"]]["outcome"],"AWAY_WIN")
        rows=add_insights(overlay_results([dict(f) for f in fixtures],updates),{})
        self.assertEqual([t["recent"][0]["result"] for t in rows[2]["match_insights"]["teams"]],["D","D"])
        self.assertEqual([t["recent"][0]["result"] for t in rows[3]["match_insights"]["teams"]],["L","W"])
        self.assertEqual(rows[0]["venue"],"Adelaide Oval, Adelaide")
        self.assertEqual(rows[1]["venue"],"The Wanderers Stadium")
        self.assertEqual(sync.merge_results(fixtures,[{**M,"status":"Day 5","matchEnded":False}],updates,ids,NOW.date())[0],updates)

    def test_current_baseline_recent_form(self):
        import json
        from pathlib import Path
        data=Path(__file__).resolve().parents[1]/"data"
        rows=json.loads((data/"fixtures_with_predictions.json").read_text())
        result=add_insights(overlay_results(rows,json.loads((data/"live_results.json").read_text())),{})
        f=next(x for x in result if x["match_id"]=="WTC27_AUS_NZ_2")
        # Check recorded historical results regardless of whether this fixture
        # has completed by the time this test is run.
        for mid,outcome in [("WTC26_AUS_BAN_1","AWAY_WIN"),("WTC26_AUS_BAN_2","HOME_WIN"),("WTC27_AUS_NZ_1","DRAW")]:
            self.assertEqual(next(x for x in result if x["match_id"]==mid)["outcome"],outcome)
        if f["status"]!="completed" and all(x["status"]!="completed" for x in result if x["match_id"] in ("WTC27_AUS_NZ_3","WTC27_AUS_NZ_4")):
            self.assertEqual([r["result"] for r in f["match_insights"]["teams"][0]["recent"]],["D","L","L","W","W"])
            self.assertEqual(f["match_insights"]["teams"][1]["recent"][0]["result"],"D")

    def test_overdue_series_retried(self):
        self.assertIn("WTC27_AUS_NZ",sync.due_groups([F],datetime(2027,1,10).date()))

if __name__ == "__main__":
    unittest.main()
