"""Protect score/minute tracking after ticket publication (no network)."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT/path).read_text(encoding="utf-8")


class LiveMonitoringContract(unittest.TestCase):
    def test_football_browser_fallback_uses_published_fixture_ids(self):
        ui=read("index.html")
        self.assertIn("async function checkEspnDirectly()",ui)
        self.assertIn("currentData.tickets",ui)
        self.assertIn("leg.fixture_id",ui)
        self.assertIn("event_id:String(event.id)",ui)
        self.assertIn("scoreDate(leg.start_utc",ui)
        self.assertIn("espn-browser-direct",ui)
        self.assertIn("minute:final?null",ui)

    def test_fairxg_browser_fallback_refreshes_verified_score_and_minute(self):
        ui = read("index.html")
        tracking = ui[ui.index("let liveScores=null;"):ui.index("function localOfferDate()")]
        tracking += ui[ui.index("let currentData=null"):ui.index("// Independent browser-side NBA")]
        scenario = r"""
const assert = require('node:assert/strict');
const document = {hidden:false};
const render = () => {};
const showRefreshStatus = () => {};
const refreshClock = () => '';
const esc = String;
let now = Date.parse('2026-11-29T14:10:00Z');
Date.now = () => now;
const leg = {
  fixture_id:'fairxg:feyenoord-vs-ajax:2026-11-29', league:'ned.1',
  start_utc:'2026-11-29T13:30:00Z', home:'Feyenoord', away:'Ajax', pick:'3+'
};
const ticket = {id:'B', matches:[leg]};
currentData = {date:'2026-11-29', tickets:[ticket]};
const home = {homeAway:'home', score:'1', team:{displayName:'Feyenoord Rotterdam',shortDisplayName:'Feyenoord'}};
const away = {homeAway:'away', score:'2', team:{displayName:'Ajax Amsterdam',shortDisplayName:'Ajax'}};
const event = {
  id:'401875535', date:leg.start_utc,
  competitions:[{competitors:[home,away]}],
  status:{type:{state:'in',shortDetail:"45'+2'"}}
};
let events = [event];
let snapshotMinute = '2026-11-29T13:00:00Z';
const placeholder = {ticket:'B',index:0,home:'Feyenoord',away:'Ajax',state:'unverified'};
const fetch = async url => {
  if(url.startsWith('./live-scores.json'))return {
    ok:true,json:async()=>({date:currentData.date,updated_at_utc:snapshotMinute,matches:[placeholder]})
  };
  assert.match(url, /ned\.1\/scoreboard\?dates=20261129&/);
  return {ok:true,json:async()=>({events})};
};
(async()=>{
  await checkEspnDirectly();
  let score = scoreFor(ticket,leg,0,currentData);
  assert.equal(score.score,'1:2');
  assert.equal(score.minute,'45+2');
  assert.equal(score.fixture_id,leg.fixture_id);
  assert.equal(score.event_id,event.id);
  assert.equal(score.result_status,'pogođen');
  assert.match(scoreLine(leg,score),/45\+2′.*1:2/);
  snapshotMinute='2026-11-29T14:10:15Z';
  await loadScores();
  assert.equal(liveScores.matches.length,1);
  assert.equal(scoreFor(ticket,leg,0,currentData).minute,'45+2');

  now+=95*1000;
  assert.equal(scoreFor(ticket,leg,0,currentData).state,'stale');
  assert.match(scoreLine(leg,scoreFor(ticket,leg,0,currentData)),/45\+2′.*1:2.*čeka se novo očitavanje/);
  events=[{...event,status:{type:{state:'in',shortDetail:'HT',description:'Halftime'}}}];
  await checkEspnDirectly();
  assert.match(scoreLine(leg,scoreFor(ticket,leg,0,currentData)),/PAUZA.*1:2/);

  now+=16*60000;
  events=[{...event,status:{type:{state:'in',shortDetail:"57'"}},
   competitions:[{competitors:[{...home,score:'2'},away]}]}];
  await checkEspnDirectly();
  assert.match(scoreLine(leg,scoreFor(ticket,leg,0,currentData)),/57′.*2:2/);

  now+=45*60000;
  events=[{...event,status:{type:{state:'post',completed:true,description:'Full Time'}},
   competitions:[{competitors:[{...home,score:'3'},away]}]}];
  await checkEspnDirectly();
  await loadScores();
  assert.match(scoreLine(leg,scoreFor(ticket,leg,0,currentData)),/Konačno: 3:2/);

  events = [
    {...event,date:'2026-11-29T14:00:00Z'},
    {...event,competitions:[{competitors:[{...home,team:away.team},{...away,team:home.team}]}]}
  ];
  liveScores = null;
  await checkEspnDirectly();
  assert.equal(liveScores.matches.length,0);
  events = [event,{...event,id:'401875536'}];
  await checkEspnDirectly();
  assert.equal(liveScores.matches.length,0);
  leg.fixture_id = 'espn:football:ned.1:401875535';
  await checkEspnDirectly();
  assert.equal(scoreFor(ticket,leg,0,currentData).score,'1:2');

  // A LiveScore ID must not be interpreted as an ESPN ID. Match by teams + kickoff.
  leg.fixture_id = 'livescore:football:ned.1:1857579';
  leg.league = 'ned.1';
  liveScores = null;
  events = [event];
  await checkEspnDirectly();
  assert.equal(scoreFor(ticket,leg,0,currentData).fixture_id,leg.fixture_id);
  assert.equal(scoreFor(ticket,leg,0,currentData).event_id,event.id);
  assert.equal(scoreFor(ticket,leg,0,currentData).score,'1:2');
  // Cached ESPN ID cannot bypass cross-provider team/time checks.
  events = [{...event,competitions:[{competitors:[{...home,team:away.team},{...away,team:home.team}]}]}];
  now+=100000;
  await checkEspnDirectly();
  assert.equal(scoreFor(ticket,leg,0,currentData).state,'stale');
  events = [event,{...event,id:'401875536'}];
  liveScores = null;
  await checkEspnDirectly();
  assert.equal(liveScores.matches.length,0);
  leg.fixture_id = 'livescore:football:egy.1:1857579';
  leg.league = 'egy.1';
  placeholder.fixture_id = leg.fixture_id;
  Object.assign(placeholder,{event_id:'1857579',league:'egy.1',source:'livescore-public',
    minute:'67',score:'2:1',state:'live'});
  snapshotMinute = new Date(now).toISOString();
  liveScores = null;
  await loadScores();
  await checkEspnDirectly();
  assert.match(scoreLine(leg,scoreFor(ticket,leg,0,currentData)),/67′.*2:1/);
})().catch(error=>{console.error(error);process.exitCode=1});
"""
        result = subprocess.run(["node"], input=tracking + scenario, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_slow_scores_are_aborted_and_live_polling_restarts(self):
        ui = read("index.html")
        code = ui[ui.index("async function fetchLiveJson("):ui.index("function mergeFootballScore(")]
        code += ui[ui.index("const LIVE_REFRESH_MS="):ui.index("// Re-render at local calendar rollover")]
        setup = r"""
const assert = require('node:assert/strict');
const document = {hidden:false};
let timeout, interval, visits=0;
const setTimeout = action => { timeout=action; };
const clearTimeout = () => {};
const setInterval = action => { interval=action; };
const fetch = (_, {signal}) => new Promise((resolve,reject) => {
  signal.addEventListener('abort',()=>reject(Error('aborted')));
});
const refreshPublishedData = () => { visits++; };
const loadScores = () => {};
const checkEspnDirectly = () => {};
const checkNbaEspnDirectly = () => {};
let now = Date.parse('2026-12-02T18:00:00Z');
Date.now = () => now;
"""
        scenario = r"""
(async()=>{
  const pending = fetchLiveJson('https://example.test/scoreboard');
  timeout();
  await assert.rejects(pending,/aborted/);
  await pollPublishedScores(true);
  assert.equal(visits,1);
  now+=29999;
  await interval();
  assert.equal(visits,1);
  now++;
  await interval();
  assert.equal(visits,2);
})().catch(error=>{console.error(error);process.exitCode=1});
"""
        result = subprocess.run(["node"], input=setup + code + scenario, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_clocks_are_visible_and_stale_is_explicit(self):
        ui=read("index.html")
        self.assertIn("live.match_phase==='half_time'",ui)
        self.assertIn("live.game_clock",ui)
        self.assertIn("preostalo",ui)
        self.assertIn("state:'stale'",ui)
        self.assertIn("Posljednji zabilježeni rezultat",ui)

    def test_main_ticket_publication_starts_score_checks(self):
        ab=read(".github/workflows/memarasix-espn-ab-publish.yml")
        c=read(".github/workflows/memarasix-scheduled-publication.yml")
        live=read(".github/workflows/memarasix-live-scores.yml")
        for publisher in (ab,c):
            self.assertIn("gh workflow run memarasix-live-scores.yml",publisher)
            self.assertIn("actions: write",publisher)
        self.assertIn("'data.json'",live)
        self.assertIn("cron: '*/5 * * * *'",live)

    def test_nba_system_has_independent_refresh(self):
        if not (ROOT/".github/workflows/nba-system-live.yml").exists() and not (ROOT/".github/workflows/nba-system-scout-publish.yml").exists():
            self.skipTest("Independent NBA system workflows are absent; separate NBA deployment is not under test")
        nba=read(".github/workflows/nba-system-live.yml")
        publisher=read(".github/workflows/nba-system-scout-publish.yml")
        self.assertIn("cron: '*/5 * * * *'",nba)
        self.assertIn("gh workflow run nba-system-live.yml",publisher)
        self.assertIn("nba_system_live.py",nba)

    def test_bank_is_not_modified_from_browser(self):
        ui=read("index.html")
        self.assertIn("banku potvrđuje GitHub",ui)
        self.assertIn("data.json?v=",ui)
        self.assertIn("live-scores.json?v=",ui)


if __name__=="__main__":
    unittest.main()
