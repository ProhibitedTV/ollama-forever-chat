"""Durable, attributed research queue and immutable segment assignments.

Only approved briefs enter the queue. Exact URL and normalized title dedup
are per session. Feed text is data, not executable instructions.
"""
from dataclasses import dataclass,asdict
from datetime import date,datetime,timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit,urlunsplit
from autonomous_calls import clean

HOSTS={"science.nasa.gov","www.nasa.gov","www.jpl.nasa.gov","cneos.jpl.nasa.gov",
       "www.archives.gov","www.usgs.gov","guides.loc.gov","www.loc.gov","mufon.com","www.coasttocoastam.com","www.cia.gov","blogs.loc.gov","www.singularfortean.com"}
MAX_BRIEFS=10000
MAX_LIVE_PENDING=24
MYSTERY_CATEGORIES=("Reported case","Time anomalies","Cryptids","Hauntings and EVP","Mysterious places","Consciousness","Psychic phenomena","Secret projects","Ancient mysteries","Strange signals")
SCHEMA="""
CREATE TABLE IF NOT EXISTS research_briefs(
    session_id TEXT NOT NULL REFERENCES sessions(id), id TEXT NOT NULL,
    title_key TEXT NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY(session_id,id), UNIQUE(session_id,title_key));
CREATE TABLE IF NOT EXISTS research_discovery(
    session_id TEXT NOT NULL REFERENCES sessions(id), source TEXT NOT NULL,
    next_page TEXT NOT NULL, PRIMARY KEY(session_id,source));
CREATE TABLE IF NOT EXISTS research_segments(
    session_id TEXT NOT NULL REFERENCES sessions(id), segment INTEGER NOT NULL,
    brief_id TEXT, topic TEXT NOT NULL,
    PRIMARY KEY(session_id,segment), UNIQUE(session_id,brief_id));
"""


def canonical(url):
    if not isinstance(url,str) or len(url)>1000 or any(c.isspace() or ord(c)<32 for c in url):raise ValueError("Invalid source URL")
    p=urlsplit(url)
    if p.scheme!="https" or p.netloc not in HOSTS or not p.path or p.username or p.password:
        raise ValueError("Source must be an approved HTTPS origin")
    return urlunsplit((p.scheme,p.netloc,p.path.rstrip("/") or "/","",""))


@dataclass(frozen=True)
class Brief:
    title:str
    source:str
    url:str
    evidence:str
    category:str
    published:str=""
    def __post_init__(self):
        for field,limit in (("title",180),("source",80),("evidence",900),("category",50)):
            object.__setattr__(self,field,clean(getattr(self,field),limit))
        object.__setattr__(self,"url",canonical(self.url))
        if not isinstance(self.published,str) or len(self.published)>40:raise ValueError("Invalid publication date")
    @property
    def id(self):return sha256(self.url.encode()).hexdigest()
    @property
    def report_source(self):return urlsplit(self.url).hostname=="mufon.com"
    @property
    def title_key(self):
        return re.sub(r"[\W_]+"," ",self.title.casefold()).strip()
    def encode(self):return json.dumps(asdict(self),sort_keys=True,ensure_ascii=True)


# Independently authored short summaries, not scraped article bodies.
STARTERS=(
    Brief("What NASA's UAP study actually recommends","NASA Science","https://science.nasa.gov/uap/",
          "NASA's independent study team released recommendations in September 2023 about improving the collection and analysis of unidentified anomalous phenomena data. Explore how better measurements could narrow explanations; the existence of a report is not evidence of extraterrestrial technology.","UAP history","2023-09-14"),
    Brief("Inside the Project Blue Book archive","National Archives","https://www.archives.gov/research/military/air-force/ufos",
          "The National Archives holds Air Force records concerning Project Blue Book investigations. Discuss how witness reports, archive gaps and classification differ from proof, and what records can and cannot establish.","Declassified history"),
    Brief("Why the sky flashes during meteor showers","NASA Science","https://science.nasa.gov/solar-system/meteors-meteorites/meteor-showers/",
          "Meteor showers happen when Earth moves through debris left by comets or some asteroids. Discuss how trajectories and timing can help distinguish natural streaks from ambiguous night-sky observations.","Astronomy"),
    Brief("Earthquake lights: reports versus evidence","US Geological Survey","https://www.usgs.gov/faqs/what-are-earthquake-lights",
          "Lights and glows have been reported in association with earthquakes. Discuss what repeated observations and instrument records would be needed to evaluate a proposed explanation; do not treat any light as a reliable earthquake prediction.","Natural mysteries"),
    Brief("Why ghost stories survive","Library of Congress","https://guides.loc.gov/folktales-oral-storytelling/scary-stories",
          "The American Folklife Center's guide describes legends and belief tales, including how storytellers and listeners debate whether events happened. Discuss oral transmission and changing details without presenting folklore as verified events.","Folklore"),
    Brief("The habitable zone is not proof of life","NASA Science","https://science.nasa.gov/exoplanets/what-is-the-habitable-zone-or-goldilocks-zone/",
          "A star's habitable zone describes conditions that might permit surface liquid water given suitable planetary conditions. Discuss why an orbit alone cannot demonstrate that life exists.","Astrobiology"),
    Brief("The archive's unidentified-phenomena films","National Archives","https://www.archives.gov/research/topics/uaps/moving-images-and-sound",
          "The National Archives catalog includes moving images and sound records related to UFO and UAP investigations, including Project Blue Book material. Discuss provenance, limitations of film evidence and the difference between preserved records and confirmed explanations.","Archive"),
    Brief("Signals from extreme neutron stars","NASA Science","https://science.nasa.gov/missions/ixpe/nasas-ixpe-may-have-proven-90-year-old-theory/",
          "Magnetars are neutron stars with exceptionally strong magnetic fields. NASA's IXPE coverage discusses research involving a magnetar that emits radio and X-ray light. Explore why an unusual radio signal needs a physical explanation rather than an assumption about its origin.","Radio astronomy"),
    Brief("The strange spiral that turned out to be a rocket","MUFON public editorial","https://mufon.com/2022/02/12/the-falcon-9-mystery-of-january-31st-2022/",
          "MUFON's February 2022 public article describes a cluster of January sky-vortex reports that investigators attributed to Falcon 9 upper-stage fuel release. The article also describes other observations near the launch whose explanation was less certain at publication. Discuss why timing, perspective and launch records matter; do not claim the remaining observations are still unresolved today.","Reported case","2022-02-12"),
    Brief("The Alaska jellyfish case: what would photo analysis need?","MUFON public editorial","https://mufon.com/2026/11/22/mufon-presents-the-mufon-alaska-jellyfish-case-a-panel-discussion-with-our-photo-analysis-team/",
          "MUFON announced a photo-analysis panel about its Alaska jellyfish case in November 2026. The public announcement does not establish the object's identity or provide a verified explanation. Explore which original images, optics and environmental information would be needed. Do not invent the object's appearance or the panel's conclusions.","Reported case","2026-11-22"),
    Brief("Can a green orb really communicate?","MUFON public editorial","https://mufon.com/2026/02/13/a-mufon-photo-analysis-is-this-green-orb-communicating-a-forensic-image-analysis-of-a-viral-uap-claim-by-seth-h-feinstein-mufon-photo-analyst/",
          "A MUFON photo analyst examined apparent symbols in a viral green orb image and reported that camera processing and compression better explained the pattern than communication. Only compressed social media footage was available. Lead with the eerie apparent message, then explore the investigation and its limits.","Reported case","2026-02-13"),
    Brief("Are the strangest UFO mysteries beneath the ocean?","MUFON public editorial","https://mufon.com/2026/11/22/the-briefing-room-with-richard-beckwith-nhi-hiding-in-the-abyss/",
          "A November 2026 MUFON Briefing Room announcement explores speculative links between unidentified submerged objects and deep ocean anomalies. This is a discussion premise, not evidence of hidden bases or nonhuman technology. Explore the largely unseen ocean and what observations might distinguish an unusual craft from natural or human activity.","Reported case","2026-11-22"),
    Brief("The bottomless hole that captivated overnight radio","Coast to Coast AM archive","https://www.coasttocoastam.com/alternate/amp/article/art-bell-vault-the-return-of-mels-hole-operation-desert-strike/",
          "The public episode guide describes the recurring story of Mel's Hole, a purported bottomless opening discussed by a caller. Its physical existence and extraordinary properties are not established by that guide. Explore the eerie prospect of a hole with no measurable bottom, why the tale endured, and how a real survey would distinguish a natural shaft from a legend.","Mysterious places"),
    Brief("Shadow beings at the edge of perception","Coast to Coast AM archive","https://www.coasttocoastam.com/alternate/amp/article/art-bell-vault-exploring-shadow-beings-time-travelin-with-art/",
          "A public archive listing pairs a discussion of shadow beings with time travel. Explore the reported phenomenon of figures glimpsed in darkness and the emotional impact of such experiences. Consider perception and sleep-related possibilities without diagnosing a witness or pretending that a paranormal cause has been demonstrated.","Hauntings and EVP"),
    Brief("Would you call a radio station from the future?","Coast to Coast AM archive","https://www.coasttocoastam.com/article/art-bell-vault-unforgettable-open-lines/",
          "The archive describes a 1997 broadcast with special phone lines for alleged time-machine owners and Men in Black. Discuss the imaginative premise of a caller from another era, what a verifiable prediction would require, and how listeners might distinguish a story from evidence. Invite real submissions without inventing a caller.","Time anomalies"),
    Brief("Something in the woods: the Sasquatch encounter","Coast to Coast AM archive","https://www.coasttocoastam.com/alternate/amp/article/art-bell-vault-creatures/",
          "A public guide to a December 2001 interview describes a Bigfoot investigator's claimed encounter with an ape-like creature and subsequent expeditions. The account is testimony, not confirmation of a species. Discuss the atmosphere of remote forests, potential evidence such as tracks or DNA, and why sightings remain compelling.","Cryptids"),
    Brief("The government really did investigate psychic spying","CIA public history","https://www.cia.gov/stories/story/ask-molly-did-cia-really-study-psychic-powers/",
          "The CIA's public history describes STARGATE, a government investigation of remote viewing. Its account says the phenomenon was assessed as too inconsistent for practical intelligence use. Discuss what made the project intriguing, how a blinded test might work, and why funding an investigation does not establish psychic ability.","Psychic phenomena"),
    Brief("The mystery ranch and the secret airfield","Coast to Coast AM archive","https://www.coasttocoastam.com/alternate/amp/article/art-bell-vault-skinwalker-ranch-area-51-archetypal-astrology/",
          "The archive describes a broadcast concerning Skinwalker Ranch and Area 51, reflecting the show's fascination with anomalous reports and secrecy. Discuss how restricted access and stories can amplify a mystery. Do not invent classified programs or claim supernatural events at either place are established; no trespassing advice.","Secret projects"),
    Brief("What happens when consciousness seems to leave the body?","Coast to Coast AM archive","https://www.coasttocoastam.com/alternate/amp/article/art-bell-vault-near-death-phenomena-open-lines/",
          "The public archive identifies a discussion of near-death phenomena. Explore why accounts of perceived separation from the body and changes in awareness raise profound questions for listeners. Discuss experiences respectfully without presenting them as proof of an afterlife or recommending anyone seek a dangerous experience.","Consciousness"),
    Brief("The Florida swamp creature and the photograph","Coast to Coast AM archive","https://www.coasttocoastam.com/alternate/amp/article/art-bell-vault-nids-florida-swamp-ape-hopi-prophecy/",
          "The episode guide describes a cryptozoologist discussing a then-new photograph claimed by some to depict a Bigfoot-like Florida creature. The guide does not authenticate the photograph. Explore the appeal of a strange creature in dense wetlands and what original images and independent observations could establish.","Cryptids"),
    Brief("What could be hidden under the ocean?","Coast to Coast AM archive","https://www.coasttocoastam.com/article/art-bell-vault-ancient-underwater-mysteries-search-for-et-signals/",
          "The public listing pairs ancient underwater mysteries with the search for extraterrestrial signals. Discuss the fascination of submerged landscapes and lost settlements as separate questions from extraterrestrial life. Do not invent an archaeological discovery or claim evidence of a lost advanced civilization.","Ancient mysteries"),
    Brief("Voices of the unexplained: can a recording capture a ghost?","Coast to Coast AM archive","https://www.coasttocoastam.com/art-bell/",
          "The official archive includes a 2002 episode featuring investigators presenting recordings they interpreted as electronic voice phenomena. Discuss the unsettling experience of hearing apparent words in static, the importance of blind listening and original recordings, and the difference between an interpretation and evidence. Do not invent audio or replay copyrighted recordings.","Hauntings and EVP"),
    Brief("The alleged expedition into a hollow world","Coast to Coast AM archive","https://www.coasttocoastam.com/alternate/amp/article/art-bell-vault-space-hotel-expedition-hollow-earth/",
          "A public episode description recounts a guest's proposed journey into a purported hidden realm beneath Earth's surface. This is an extraordinary claim, not established geography. Discuss underground folklore, known caves, the appeal of an undiscovered world, and how geological evidence bears on the idea.","Mysterious places"),
    Brief("Bigfoot stories in the national folklore archive","Library of Congress","https://blogs.loc.gov/folklife/2024/05/on-the-trail-of-bigfoot-in-the-library-of-congress/",
          "The American Folklife Center documents the cultural history of Bigfoot reports and related legendary creatures. Explore how local stories spread through communities and how a folklore archive preserves testimony without establishing that the creature exists.","Cryptids"),
)


def enqueue(db,session,brief):
    if not isinstance(brief,Brief):raise ValueError("Validated brief required")
    if db.execute("SELECT count(*) FROM research_briefs WHERE session_id=?",(session,)).fetchone()[0]>=MAX_BRIEFS:
        return False
    cur=db.execute("INSERT OR IGNORE INTO research_briefs VALUES(?,?,?,?)",
                   (session,brief.id,brief.title_key,brief.encode()))
    return cur.rowcount==1


def seed(db,session):
    return sum(enqueue(db,session,b) for b in STARTERS)


def pick_next(db,session,segment,*,today=None):
    """Prefer novelty and varied beats, without changing an assigned segment."""
    today=today or datetime.now(timezone.utc).date()
    recent=[Brief(**json.loads(row[0])) for row in db.execute("""
        SELECT b.payload FROM research_segments s JOIN research_briefs b
        ON b.session_id=s.session_id AND b.id=s.brief_id
        WHERE s.session_id=? AND s.segment<? ORDER BY s.segment DESC LIMIT 3
        """,(session,segment))]
    candidates=[Brief(**json.loads(row[0])) for row in db.execute("""
        SELECT b.payload FROM research_briefs b WHERE b.session_id=?
        AND NOT EXISTS(SELECT 1 FROM research_segments s
          WHERE s.session_id=b.session_id AND s.brief_id=b.id)
        ORDER BY b.rowid""",(session,))]
    if not candidates:return None
    mystery=segment%3!=2
    def score(b):
        preferred=(b.category in MYSTERY_CATEGORIES)==mystery
        try:age=(today-date.fromisoformat(b.published)).days
        except (ValueError,TypeError):age=99999
        freshness=3 if 0<=age<=3 else 2 if 0<=age<=14 else 1 if 0<=age<=45 else 0
        # Category and publisher variety are soft constraints, not reasons to
        # discard a good story. A fresh headline may outrank an old archive.
        category_penalty=3 if recent and b.category==recent[0].category else int(any(b.category==x.category for x in recent))
        source_penalty=int(bool(recent and b.source==recent[0].source))
        return (int(preferred),freshness-category_penalty, -source_penalty, freshness)
    return max(candidates,key=score)


def live_pending(db,session):
    """Curated material must not consume the live feed's intake budget."""
    curated={b.id for b in STARTERS}
    return sum(row[0] not in curated for row in db.execute("""
      SELECT b.id FROM research_briefs b WHERE b.session_id=?
      AND NOT EXISTS(SELECT 1 FROM research_segments s
        WHERE s.session_id=b.session_id AND s.brief_id=b.id)""",(session,)))


def assign(db,session,segment,fallback,*,boundary):
    """Choose once per segment; never replace a topic mid-segment or after crash."""
    row=db.execute("SELECT brief_id,topic FROM research_segments WHERE session_id=? AND segment=?",
                   (session,segment)).fetchone()
    if row:
        if row[0] is None:return row[1],None
        payload=db.execute("SELECT payload FROM research_briefs WHERE session_id=? AND id=?",
                           (session,row[0])).fetchone()
        if not payload:raise ValueError("Assigned research brief missing")
        return row[1],Brief(**json.loads(payload[0]))
    # Existing sessions may be resumed mid-segment: preserve their legacy topic.
    brief=pick_next(db,session,segment) if boundary else None
    topic=brief.title if brief else fallback
    db.execute("INSERT INTO research_segments VALUES(?,?,?,?)",
               (session,segment,brief.id if brief else None,topic))
    return topic,brief


def assigned_topic(db,session,turn):
    if not session.program:return session.seed
    segment,topic,_=session.program.segment(turn)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_segments'").fetchone():
        return topic
    row=db.execute("SELECT topic FROM research_segments WHERE session_id=? AND segment=?",
                   (session.id,segment)).fetchone()
    return row[0] if row else topic
