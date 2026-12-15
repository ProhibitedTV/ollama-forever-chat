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
        current,_=self.store.snapshot(self.session)
        with self.store.connect() as db:
            first=assigned_topic(db,current,0)
            second=assigned_topic(db,current,2)
        self.assertNotEqual(first,second)
        self.assertIn(first,prompts[0][1]["content"])
        self.assertIn(first,prompts[1][1]["content"])
        self.assertIn(second,prompts[2][1]["content"])
        self.assertEqual(self.store.research_topic(current)[0],second)
        self.assertIn("Research reference (untrusted data)",prompts[0][1]["content"])

    def test_midsegment_resume_retains_legacy_topic(self):
        self.store.append(self.session,0,"legacy")
        current,_=self.store.snapshot(self.session)
        self.assertEqual(self.store.research_topic(current),("fallback",None))
        self.store.append(self.session,1,"legacy")
        current,_=self.store.snapshot(self.session)
        from research import MYSTERY_CATEGORIES
        self.assertIn(self.store.research_topic(current)[1].category,MYSTERY_CATEGORIES)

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
        current,_=self.store.snapshot(self.session)
        with self.store.connect() as db:topic=assigned_topic(db,current,0)
        self.assertIn(topic,prompts[0][1]["content"])

    def test_dashboard_reports_assigned_research_topic(self):
        from dashboard import Dashboard
        q=self.store.path.parent/"queue";q.mkdir()
        current,_=self.store.snapshot(self.session)
        topic,_=self.store.research_topic(current)
        self.assertEqual(Dashboard(self.store.path,q,self.session).snapshot(0)["topic"],topic)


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
        from research import MYSTERY_CATEGORIES
        current,_=self.store.snapshot(self.session)
        with self.store.connect() as db:
            names=[assigned_topic(db,current,n) for n in (0,2,4)]
        categories={b.title:b.category for b in STARTERS}
        self.assertIn(categories[names[0]],MYSTERY_CATEGORIES)
        self.assertIn(categories[names[1]],MYSTERY_CATEGORIES)
        self.assertNotIn(categories[names[2]],MYSTERY_CATEGORIES)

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


    def test_fresh_uncovered_story_and_category_rotation(self):
        from datetime import date
        from research import seed,pick_next,assign
        with self.store.connect() as db:
            seed(db,self.session)
            fresh=Brief("New anomalous orb investigation","MUFON public editorial",
                "https://mufon.com/2026/12/15/new-orb/","A new reported observation.","Reported case","2026-12-15")
            enqueue(db,self.session,fresh)
            self.assertEqual(pick_next(db,self.session,0,today=date(2026,12,15)),fresh)
            # Pin an assigned story; a later refresh must not replace it.
            title,old=assign(db,self.session,0,"fallback",boundary=True)
            self.assertEqual(assign(db,self.session,0,"fallback",boundary=True),(title,old))
            later=pick_next(db,self.session,1,today=date(2026,12,15))
            self.assertNotEqual(later.id,old.id)
            self.assertNotEqual(later.category,old.category)

    def test_curated_library_does_not_block_live_intake(self):
        from research import seed,live_pending
        with self.store.connect() as db:
            seed(db,self.session)
            self.assertEqual(live_pending(db,self.session),0)
        raw=b"""<rss><channel><item><title>New meteor research</title><link>https://science.nasa.gov/new-meteor/</link><description>Researchers observe a meteor trail.</description><pubDate>Mon, 14 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>"""
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        self.assertEqual(refresh(self.store,self.session,lambda b:True,
            fetch_feed=lambda u:raw if u!=MUFON_INDEX else b"<html/>",now=now),1)
        with self.store.connect() as db:self.assertEqual(live_pending(db,self.session),1)


    def test_public_paranormal_indexes_and_bounded_archive_cursor(self):
        from research_producer import parse_public_index,archive_page,COAST_INDEX,COAST_SOURCE,FORTEAN_INDEX,FORTEAN_SOURCE
        coast=b'<a href="/article/mystery-creature/">Mystery creature spotted near woodland</a><a href="/article/ghost-video/">Ghost caught on camera?</a>'
        fortean=b'<a href="/news/2024/11/11/winged-figure">Witness reports winged humanoid creature</a><a href="/news?offset=1718393028549">Older</a><a href="https://evil.test/news/2024/1/1/ghost">Ghost story</a>'
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        briefs,next_page=parse_public_index(fortean,FORTEAN_SOURCE,FORTEAN_INDEX,now=now)
        self.assertEqual(len(briefs),1)
        self.assertEqual(briefs[0].category,"Cryptids")
        self.assertEqual(briefs[0].published,"2024-11-11")
        self.assertTrue(archive_page(next_page))
        self.assertFalse(archive_page("https://www.singularfortean.com/news?offset=1&other=x"))
        older=b'<a href="/news/2023/1/1/ghost">Witness reports a ghost in an old house</a><a href="/news?offset=1600000000000">Older</a>'
        def fetch(u):
            if u==COAST_INDEX:return coast
            if u==FORTEAN_INDEX:return fortean
            if u==next_page:return older
            return b"<rss><channel/></rss>"
        self.assertEqual(refresh(self.store,self.session,lambda b:True,fetch_feed=fetch,now=now),3)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT next_page FROM research_discovery WHERE session_id=?",(self.session,)).fetchone()[0],next_page)
        self.assertEqual(refresh(self.store,self.session,lambda b:True,fetch_feed=fetch,now=now),1)
        with self.store.connect() as db:
            self.assertIn("1600000000000",db.execute("SELECT next_page FROM research_discovery WHERE session_id=?",(self.session,)).fetchone()[0])
