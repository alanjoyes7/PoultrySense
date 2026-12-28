"""Atlas storage for one farm. Media and invitations are independent of farm resets."""

import time
from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean

from fastapi import HTTPException
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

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
        db.hens.create_index("marker", unique=True, sparse=True)
        for key, default in (("limits", DEFAULT_LIMITS), ("nest", EMPTY_NEST)):
            db.settings.update_one({"_id": key}, {"$setOnInsert": default}, upsert=True)

    def transaction(self, fn):
        with self.client.start_session() as session:
            return session.with_transaction(fn)

    def register(self, hen):
        try:
            result = self.db.hens.update_one(
                {"tag": hen.tag}, {"$setOnInsert": hen.model_dump(exclude_none=True)}, upsert=True
            )
        except DuplicateKeyError as exc:
            raise HTTPException(409, "Tag or visual marker already registered") from exc
        if result.upserted_id is None:
            raise HTTPException(409, "Tag already registered")
        return {"ok": True}

    def assign_marker(self, tag, marker):
        change = {"$unset": {"marker": ""}} if marker is None else {"$set": {"marker": marker}}
        try:
            result = self.db.hens.update_one({"tag": tag}, change)
        except DuplicateKeyError as exc:
            raise HTTPException(409, "Marker already assigned") from exc
        if not result.matched_count:
            raise HTTPException(404, "Bird not found")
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

    def record(self, data, reading=False, *, expected_marker=...):
        now = int(time.time())
        item = dict(data.model_dump(), t=now, created=datetime.now(timezone.utc))
        table = self.db.readings if reading else self.db.events

        def change(session):
            if item.get("tag"):
                bird = self.db.hens.find_one({"tag": item["tag"]}, session=session)
                if not bird:
                    raise HTTPException(404, "Register this tag first")
                if expected_marker is not ... and expected_marker != bird.get("marker"):
                    raise HTTPException(409, "Marker changed. Refresh the flock.")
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

        # Aggregate together so the dashboard does not download days of raw video
        # observations or make multiple round trips per registered bird.
        summaries = defaultdict(list)
        motion = {"$eq": ["$kind", "activity"]}
        for row in db.events.aggregate([
            {"$match": {"kind": {"$in": ["activity", "visit", "intake"]},
                        "t": {"$gt": now - 6 * DAY, "$lte": now}}},
            {"$group": {
                "_id": {"tag": "$tag", "hour": {"$floor": {"$divide": [
                    {"$subtract": [now, "$t"]}, 3600
                ]}}},
                "visits": {"$sum": {"$cond": [motion, 0, 1]}},
                "count": {"$sum": {"$cond": [motion, 1, 0]}},
                "activity": {"$avg": {"$cond": [motion, "$value", None]}},
            }},
        ]):
            key = row["_id"]
            if key["hour"] % 24 < 6:
                summaries[key["tag"]].append(dict(
                    d=key["hour"] // 24, h=key["hour"] % 24, visits=row["visits"],
                    activity=row["activity"] if row["count"] >= 10 else None,
                ))
        observations = defaultdict(list)
        for item in db.events.find({"$or": [
            {"kind": "activity", "t": {"$gt": now - 3600, "$lte": now}},
            *[{"kind": "activity", "behaviour": {"$ne": None},
               "t": {"$gt": now - d*DAY - 3600, "$lte": now - d*DAY}} for d in range(1, 6)],
            {"kind": {"$in": ["egg", "no_egg", "intake"]}, "t": {"$gt": now - 8 * DAY, "$lte": now}},
        ]}, fields).sort(desc):
            observations[item["tag"]].append(item)
        seen = {row["_id"]: row["t"] for row in db.events.aggregate([
            {"$match": {"kind": "activity", "t": {"$lte": now}}},
            {"$group": {"_id": "$tag", "t": {"$max": "$t"}}},
        ])}
        hens = []
        for hen in db.hens.find({}, {"_id": 0}).sort("tag", 1):
            tag = hen["tag"]
            hens.append(describe(hen, now, summaries[tag], seen.get(tag), observations[tag]))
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
