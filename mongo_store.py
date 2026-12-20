"""Atlas storage for one farm. Media and invitations are independent of farm resets."""

import time
from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean

from fastapi import HTTPException
from pymongo import MongoClient

DAY = 86400
DEFAULT_LIMITS = dict(temp=32, humidity=80, feed=1, gas=None)
EMPTY_NEST = dict(balance=0, paused=0, revision=0)


class Farm:
    def __init__(self, uri):
        self.client = MongoClient(
            uri,
            serverSelectionTimeoutMS=10000,
            connectTimeoutMS=8000,
            maxPoolSize=12,
            timeoutMS=30000,
        )
        self.db = self.client["poultrysense"]

    def initialize(self):
        db = self.db
        self.client.admin.command("ping")
        for coll in (db.events, db.readings):
            coll.create_index("created", expireAfterSeconds=90 * DAY)
            coll.create_index("id", unique=True)
            coll.create_index([("t", -1), ("_id", -1)])
        db.events.create_index([("tag", 1), ("t", -1)])
        db.events.create_index([("kind", 1), ("t", -1)])
        db.ledger.create_index("t")
        db.hens.create_index("tag", unique=True)
        for key, default in (("limits", DEFAULT_LIMITS), ("nest", EMPTY_NEST)):
            db.settings.update_one({"_id": key}, {"$setOnInsert": default}, upsert=True)

    def transaction(self, fn):
        with self.client.start_session() as session:
            return session.with_transaction(fn)

    def register(self, hen):
        result = self.db.hens.update_one(
            {"tag": hen.tag}, {"$setOnInsert": hen.model_dump()}, upsert=True
        )
        if result.upserted_id is None:
            raise HTTPException(409, "Tag already registered")
        return {"ok": True}

    def remove(self, tag):
        def change(session):
            if not self.db.hens.delete_one({"tag": tag}, session=session).deleted_count:
                raise HTTPException(404, "Hen no longer registered")
            self.db.events.delete_many({"tag": tag}, session=session)

        self.transaction(change)
        return {"ok": True}

    def reset(self):
        def change(session):
            for table in ("hens", "events", "readings", "ledger"):
                self.db[table].delete_many({}, session=session)
            self.db.settings.update_one(
                {"_id": "limits"}, {"$set": DEFAULT_LIMITS}, session=session
            )
            self.db.settings.update_one(
                {"_id": "nest"},
                {"$set": {"balance": 0, "paused": 0}, "$inc": {"revision": 1}},
                session=session,
            )

        self.transaction(change)
        return {"ok": True}

    def record(self, data, reading=False):
        now = int(time.time())
        item = dict(data.model_dump(), t=now, created=datetime.now(timezone.utc))
        table = self.db.readings if reading else self.db.events

        def change(session):
            if item.get("tag") and not self.db.hens.find_one(
                {"tag": item["tag"]}, session=session
            ):
                raise HTTPException(404, "Register this tag first")
            added = (
                table.update_one(
                    {"id": data.id},
                    {"$setOnInsert": item},
                    upsert=True,
                    session=session,
                ).upserted_id
                is not None
            )
            if added and item.get("kind") == "eggs_visible":
                count = int(item["value"])
                nest = self.db.settings.find_one({"_id": "nest"}, session=session)
                increase = count - nest["balance"]
                if nest["paused"] and increase <= 0:
                    self.adjust(0, False, session)
                elif not nest["paused"] and increase > 0:
                    self.adjust(increase, False, session)
                    self.log(now, "seen", increase, session)
            return {"added": added}

        return (
            self.transaction(change)
            if item.get("tag") or item.get("kind") == "eggs_visible"
            else change(None)
        )

    def adjust(self, delta, paused, session):
        self.db.settings.update_one(
            {"_id": "nest"},
            {
                "$inc": {"revision": 1, "balance": delta},
                "$set": {"paused": int(paused)},
            },
            session=session,
        )

    def log(self, now, kind, qty, session):
        self.db.ledger.insert_one(
            dict(t=now, kind=kind, qty=qty, voided=0), session=session
        )

    def production(self, tz, action=None):
        from datetime import timedelta

        now = int(time.time())
        today = datetime.fromtimestamp(now, tz).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start = int(today.timestamp()) - 29 * DAY

        def current(session):
            nest = self.db.settings.find_one(
                {"_id": "nest"}, {"_id": 0}, session=session
            )
            latest = self.db.ledger.find_one(
                {"kind": "seen", "voided": 0}, sort=[("_id", -1)], session=session
            )
            if action:
                if (
                    nest["paused"]
                    or not nest["balance"]
                    or action.revision != nest["revision"]
                ):
                    raise HTTPException(409, "Nest changed. Refresh and try again.")
                undo = action.action == "undo"
                qty = latest["qty"] if undo else nest["balance"]
                if undo:
                    self.db.ledger.update_one(
                        {"_id": latest["_id"]}, {"$set": {"voided": 1}}, session=session
                    )
                self.log(now, "undo" if undo else "collected", qty, session)
                self.adjust(-qty, True, session)
                nest = self.db.settings.find_one(
                    {"_id": "nest"}, {"_id": 0}, session=session
                )
                latest = self.db.ledger.find_one(
                    {"kind": "seen", "voided": 0}, sort=[("_id", -1)], session=session
                )
            days = [
                dict(
                    date=(today - timedelta(days=i)).strftime("%d %b"),
                    seen=0,
                    collected=0,
                )
                for i in reversed(range(30))
            ]
            for row in self.db.ledger.find(
                {
                    "t": {"$gte": start, "$lte": now},
                    "voided": 0,
                    "kind": {"$in": ["seen", "collected"]},
                },
                session=session,
            ):
                days[(row["t"] - start) // DAY][row["kind"]] += row["qty"]
            history = list(
                self.db.ledger.find({}, {"_id": 0}, session=session)
                .sort("_id", -1)
                .limit(12)
            )
            return dict(
                **nest,
                days=days,
                history=history,
                undo=latest["qty"] if latest and nest["balance"] else 0,
            )

        return self.transaction(current)

    def state(self, now, describe):
        db = self.db
        fields = {"_id": 0, "created": 0}
        desc = [("t", -1), ("_id", -1)]
        latest = db.readings.find_one({}, fields, sort=desc)
        events = list(db.events.find({}, fields).sort(desc).limit(60))
        chart = []
        groups = defaultdict(list)
        for r in db.readings.find({"t": {"$gt": now - DAY}}, fields):
            groups[r["t"] // 3600].append(r)
        for _, rows in sorted(groups.items()):
            entry = {"t": max(r["t"] for r in rows)}
            for k, digits in (("temp", 1), ("humidity", 1), ("feed", 2)):
                values = [r[k] for r in rows if r[k] is not None]
                entry[k] = round(mean(values), digits) if values else None
            chart.append(entry)
        visible = {}
        for kind in ("birds_visible", "eggs_visible"):
            row = db.events.find_one(
                {"kind": kind, "t": {"$gt": now - 60}}, fields, sort=desc
            )
            visible[kind] = int(row["value"]) if row else None

        def last(kinds):
            r = db.events.find_one({"kind": {"$in": kinds}}, {"t": 1}, sort=desc)
            return r["t"] if r else None

        hens = []
        for hen in db.hens.find({}, {"_id": 0}).sort("tag", 1):
            tag = hen["tag"]
            seen = db.events.find_one(
                {"tag": tag, "kind": "activity"}, {"t": 1}, sort=desc
            )
            hours = defaultdict(lambda: {"activity": [], "visits": 0})
            eggs = 0
            for item in db.events.find(
                {"tag": tag, "t": {"$gt": now - 6 * DAY, "$lte": now}}, fields
            ):
                age = now - item["t"]
                if item["kind"] == "egg" and age < DAY:
                    eggs += 1
                if age % DAY >= 21600:
                    continue
                bucket = hours[age // 3600]
                if item["kind"] == "activity":
                    bucket["activity"].append(item["value"])
                if item["kind"] == "visit":
                    bucket["visits"] += 1
            summary = [
                dict(
                    d=h // 24,
                    visits=b["visits"],
                    activity=mean(b["activity"]) if len(b["activity"]) >= 10 else None,
                )
                for h, b in hours.items()
            ]
            hens.append(describe(hen, now, summary, seen["t"] if seen else None, eggs))
        return (
            db.settings.find_one({"_id": "limits"}, {"_id": 0}),
            hens,
            latest,
            chart,
            events,
            visible,
            last(["activity"]),
            last(["activity", "uncertain", "birds_visible"]),
        )
