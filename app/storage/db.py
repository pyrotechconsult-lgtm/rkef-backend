"""Durable store (SQLite for the demo, PostgreSQL through DATABASE_URL). Results are immutable; audit rows form a hash chain."""
from __future__ import annotations
import datetime as dt
import gzip
import hashlib
import json
from sqlalchemy import Column, DateTime, Float, Integer, LargeBinary, MetaData, String, Table, Text, create_engine, func, select, text
from sqlalchemy.pool import StaticPool

md = MetaData()
schema_version = Table("schema_version", md, Column("version", Integer, primary_key=True), Column("applied_at", DateTime))
runs = Table("runs", md, Column("id", String(32), primary_key=True), Column("name", String(120)), Column("owner", String(64), index=True), Column("line", String(64)), Column("mode", String(16)), Column("status", String(16), index=True), Column("version", Integer),
             Column("progress", Float), Column("created_at", DateTime, index=True), Column("finished_at", DateTime), Column("scenario", Text), Column("scenario_hash", String(16)), Column("result", LargeBinary), Column("error", Text), Column("summary", Text))
versions = Table("run_versions", md, Column("run_id", String(32), primary_key=True), Column("version", Integer, primary_key=True), Column("scenario", Text), Column("result", LargeBinary), Column("created_at", DateTime))
events = Table("run_events", md, Column("run_id", String(32), primary_key=True), Column("event_id", String(80), primary_key=True), Column("payload", Text), Column("created_at", DateTime))
recs = Table("recommendations", md, Column("id", String(40), primary_key=True), Column("run_id", String(32), index=True), Column("run_version", Integer), Column("seq", Integer), Column("status", String(16)), Column("version", Integer), Column("payload", Text), Column("created_at", DateTime), Column("expires_at", DateTime))
reviews = Table("reviews", md, Column("id", Integer, primary_key=True, autoincrement=True), Column("rec_id", String(40), index=True), Column("decision", String(12)), Column("reason", Text), Column("reviewer", String(64)), Column("created_at", DateTime))
audit = Table("audit", md, Column("id", Integer, primary_key=True, autoincrement=True), Column("at", DateTime), Column("actor", String(64)), Column("action", String(48)), Column("target", String(80)), Column("detail", Text), Column("prev_hash", String(64)), Column("hash", String(64)))
MIGRATIONS = {1: [schema_version, runs, versions, events, recs, reviews, audit]}


def now():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def pack(o):
    return gzip.compress(json.dumps(o, separators=(",", ":"), allow_nan=False).encode(), 5)


def unpack(b):
    return json.loads(gzip.decompress(b))


class Store:
    def __init__(self, url):
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        kw = {}
        if url.startswith("sqlite"):
            kw["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url:
                kw["poolclass"] = StaticPool
        self.e = create_engine(url, pool_pre_ping=True, **kw)

    # migrations: forward-only list with an explicit, tested rollback of the newest version
    def upgrade(self):
        md.create_all(self.e, tables=[schema_version])
        with self.e.begin() as c:
            v = c.execute(select(func.max(schema_version.c.version))).scalar() or 0
        for k in sorted(MIGRATIONS):
            if k > v:
                md.create_all(self.e, tables=MIGRATIONS[k])
                with self.e.begin() as c:
                    c.execute(schema_version.insert().values(version=k, applied_at=now()))
        with self.e.begin() as c:                              # a restart is the only owner: unfinished jobs are declared interrupted, never resumed silently
            c.execute(runs.update().where(runs.c.status.in_(("queued", "running"))).values(status="interrupted", error="Service restarted before the run finished. Submit it again."))

    def downgrade(self, to=0):
        for k in sorted(MIGRATIONS, reverse=True):
            if k > to:
                md.drop_all(self.e, tables=[t for t in MIGRATIONS[k] if t is not schema_version])
                with self.e.begin() as c:
                    c.execute(schema_version.delete().where(schema_version.c.version == k))

    def ping(self):
        with self.e.connect() as c:
            c.execute(text("select 1"))

    def log(self, actor, action, target, detail=""):
        with self.e.begin() as c:
            p = c.execute(select(audit.c.hash).order_by(audit.c.id.desc()).limit(1)).scalar() or "0" * 64
            t = now(); h = hashlib.sha256(f"{p}|{t.isoformat()}|{actor}|{action}|{target}|{detail}".encode()).hexdigest()
            c.execute(audit.insert().values(at=t, actor=actor, action=action, target=target, detail=detail[:2000], prev_hash=p, hash=h))

    def verify_audit(self):
        p = "0" * 64
        with self.e.connect() as c:
            for r in c.execute(select(audit).order_by(audit.c.id)):
                h = hashlib.sha256(f"{p}|{r.at.isoformat()}|{r.actor}|{r.action}|{r.target}|{r.detail}".encode()).hexdigest()
                if r.prev_hash != p or r.hash != h:
                    return dict(ok=False, broken_at=r.id)
                p = h
        return dict(ok=True, head=p)
