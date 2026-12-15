from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from programming import Program,Host
from research import STARTERS,Brief,enqueue,assigned_topic
from research_producer import parse,refresh,parse_mufon,MUFON_INDEX
from session_store import SessionStore
from durable_chat import run_session


class ResearchTests(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        self.store=SessionStore(Path(t.name)/"session.db")
        program=Program((Host("Elias","Curious"),Host("Grant","Skeptic")),("fallback",),2)
        self.session=self.store.create("a","b","seed",program).id

    def test_durable_distinct_segment_assignments_and_prompt(self):
        prompts=[]
        run_session(self.store,self.session,lambda m,p:(prompts.append(p) or "A grounded observation"),
                    lambda _:None,max_turns=3,research_topic=self.store.research_topic)
        reports=[b for b in STARTERS if b.report_source]
        self.assertIn(reports[0].title,prompts[0][1]["content"])
        self.assertIn(reports[0].title,prompts[1][1]["content"])
        self.assertIn(reports[1].title,prompts[2][1]["content"])
        self.assertIn("MUFON public editorial",prompts[0][1]["content"])
        self.assertNotIn(reports[0].evidence,prompts[0][0]["content"])
        current,_=self.store.snapshot(self.session)
        with self.store.connect() as db:
            self.assertEqual(assigned_topic(db,current,0),reports[0].title)
            self.assertEqual(assigned_topic(db,current,2),reports[1].title)
        self.assertEqual(self.store.research_topic(current)[1],reports[1])

    def test_midsegment_resume_retains_legacy_topic(self):
        self.store.append(self.session,0,"legacy")
        current,_=self.store.snapshot(self.session)
        self.assertEqual(self.store.research_topic(current),("fallback",None))
        self.store.append(self.session,1,"legacy")
        current,_=self.store.snapshot(self.session)
        self.assertEqual(self.store.research_topic(current)[1],next(b for b in STARTERS if b.report_source))

    def test_url_and_title_dedup(self):
        with self.store.connect() as db:
            self.assertTrue(enqueue(db,self.session,STARTERS[0]))
            self.assertFalse(enqueue(db,self.session,STARTERS[0]))
            b=Brief(STARTERS[0].title,"NASA","https://science.nasa.gov/other/","Evidence","Science")
            self.assertFalse(enqueue(db,self.session,b))
        with self.assertRaises(ValueError):Brief("Title","Fake","https://evil.example/","Evidence","Science")

    def test_feed_only_relevant_fresh_items_and_review(self):
        raw=b"""<rss><channel><item><title>New meteor research</title><link>https://science.nasa.gov/meteor-test/</link><description>Researchers observe a meteor trail.</description><pubDate>Mon, 14 Dec 2026 12:00:00 GMT</pubDate></item><item><title>Old comet</title><link>https://science.nasa.gov/old/</link><description>Comet research.</description><pubDate>Mon, 14 Dec 2020 12:00:00 GMT</pubDate></item></channel></rss>"""
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        self.assertEqual(len(list(parse(raw,"NASA Science",now=now))),1)
        self.assertEqual(refresh(self.store,self.session,lambda b:False,fetch_feed=lambda u:raw,now=now),0)
        self.assertEqual(refresh(self.store,self.session,lambda b:True,fetch_feed=lambda u:raw,now=now),1)
        self.assertEqual(refresh(self.store,self.session,lambda b:True,fetch_feed=lambda u:raw,now=now),0)
        with self.assertRaises(ValueError):list(parse(b'<!DOCTYPE rss><rss/>',"NASA"))


    def test_mailbox_at_boundary_does_not_displace_segment_assignment(self):
        prompts=[]
        run_session(self.store,self.session,lambda m,p:(prompts.append(p) or "A grounded observation"),
                    lambda _:None,max_turns=2,research_topic=self.store.research_topic,
                    caller_reply=lambda s,m:"Listener report" if s.next_turn==0 else None)
        self.assertEqual(len(prompts),1)
        self.assertIn(next(b.title for b in STARTERS if b.report_source),prompts[0][1]["content"])

    def test_dashboard_reports_assigned_research_topic(self):
        from dashboard import Dashboard
        q=self.store.path.parent/"queue";q.mkdir()
        current,_=self.store.snapshot(self.session)
        self.store.research_topic(current)
        self.assertEqual(Dashboard(self.store.path,q,self.session).snapshot(0)["topic"],next(b.title for b in STARTERS if b.report_source))


    def test_public_mufon_index_only_dated_heading_links(self):
        raw=b"""<html><h3><a href="/2026/12/10/strange-lights-case/">Strange lights case: photo analysis</a></h3>
        <h3><a href="/2026/12/10/political-case/">UFO case: buy tickets</a></h3>
        <h3><a href="https://report.andrus.ai/2026/12/10/report/">UFO case</a></h3>
        <h3><a href="/2020/12/10/old-case/">Old UFO case</a></h3>
        <a href="/2026/12/10/private-case/">Private UFO sighting</a></html>"""
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        briefs=list(parse_mufon(raw,now=now))
        self.assertEqual(len(briefs),1)
        self.assertTrue(briefs[0].report_source)
        self.assertIn("Only the headline",briefs[0].evidence)
        self.assertEqual(briefs[0].url,"https://mufon.com/2026/12/10/strange-lights-case")
        self.assertEqual(refresh(self.store,self.session,lambda b:True,
            fetch_feed=lambda u:raw if u==MUFON_INDEX else b"<rss><channel/></rss>",now=now),1)
        self.assertEqual(refresh(self.store,self.session,lambda b:True,
            fetch_feed=lambda u:raw if u==MUFON_INDEX else b"<rss><channel/></rss>",now=now),0)

    def test_curated_mufon_briefs_are_attributed(self):
        from durable_chat import structured_messages
        current,_=self.store.snapshot(self.session)
        brief=next(b for b in STARTERS if b.report_source)
        messages=structured_messages(current,[],research=(brief.title,brief))
        self.assertIn("not an independently verified case",messages[0]["content"])
        self.assertIn("MUFON public editorial",messages[1]["content"])

    def test_strange_reports_get_two_slots_then_science(self):
        prompts=[]
        run_session(self.store,self.session,lambda m,p:(prompts.append(p) or "An observation"),lambda _:None,max_turns=6,research_topic=self.store.research_topic)
        self.assertIn("MUFON public editorial",prompts[0][1]["content"])
        self.assertIn("MUFON public editorial",prompts[2][1]["content"])
        self.assertIn("NASA Science",prompts[4][1]["content"])

    def test_expanded_archive_topics_and_storytelling(self):
        from research import MYSTERY_CATEGORIES
        from durable_chat import structured_messages
        topics={b.category for b in STARTERS}
        self.assertTrue({"Cryptids","Time anomalies","Hauntings and EVP","Psychic phenomena","Consciousness","Secret projects","Ancient mysteries","Mysterious places"}<=topics)
        current,_=self.store.snapshot(self.session)
        brief=next(b for b in STARTERS if b.category=="Time anomalies")
        messages=structured_messages(current,[],research=(brief.title,brief))
        self.assertIn("intimate overnight mystery radio",messages[0]["content"])
        self.assertIn("Never fabricate a witness, live call",messages[0]["content"])
        self.assertNotIn(brief.evidence,messages[0]["content"])
        self.assertIn(brief.evidence,messages[1]["content"])
        with self.store.connect() as db:
            from research import seed,assign
            seed(db,self.session)
            chosen=[assign(db,self.session,n,"fallback",boundary=True)[1] for n in range(len(STARTERS))]
        self.assertEqual(len({b.id for b in chosen}),len(STARTERS))
        self.assertIn("Time anomalies",{b.category for b in chosen[:15]})
