"""Inspectable changes in individual routines. Never infer disease or intake."""

from statistics import median

from pydantic import BaseModel, ConfigDict, Field, model_validator

DAY = 86400


class Behaviour(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    walking: float = Field(ge=0, le=33)
    resting: float = Field(ge=0, le=33)
    eating: float | None = Field(ge=0, le=33)
    drinking: float | None = Field(ge=0, le=33)
    uncertain: float = Field(ge=0, le=33)
    peers: float = Field(ge=0, le=33)
    apart: float = Field(ge=0, le=33)

    @model_validator(mode="after")
    def check_times(self):
        seconds = (
            self.walking
            + self.resting
            + (self.eating or 0)
            + (self.drinking or 0)
            + self.uncertain
        )
        if (
            not 28 <= seconds <= 33
            or self.apart > self.peers
            or self.peers > seconds + 0.05
        ):
            raise ValueError("Invalid observation durations")
        return self


def behaviour_report(samples, now):
    """Compare the last hour with the same hour on five previous days."""
    groups = [[] for _ in range(6)]
    for stamp, values in samples:
        day, offset = divmod(now - stamp, DAY)
        if 0 <= day < len(groups) and offset < 3600:
            groups[day].append((stamp, values))
    names = {
        "walking": "Walking",
        "resting": "Resting",
        "eating": "Possible feeding",
        "drinking": "Possible drinking",
        "apart": "Separation",
    }
    rows = []
    for key, label in names.items():
        history = []
        for group in groups:
            seen = seconds = unknown = 0
            # Multiple cameras must not inflate coverage by reporting concurrently.
            previous = None
            for stamp, v in sorted(group, key=lambda entry: entry[0]):
                if v[key] is None or (previous is not None and stamp - previous < 25):
                    continue
                duration = (
                    v["peers"]
                    if key == "apart"
                    else sum(
                        v[k] or 0
                        for k in (
                            "walking",
                            "resting",
                            "eating",
                            "drinking",
                            "uncertain",
                        )
                    )
                )
                if duration <= 0:
                    continue
                previous = stamp
                seen += duration
                if key != "apart":
                    unknown += v["uncertain"]
                seconds += v[key]
            usable = seen >= 600 and unknown <= seen * 0.5
            history.append(
                {
                    "seconds": round(seconds, 1),
                    "observed": round(seen, 1),
                    "uncertain": round(unknown, 1),
                    "percent": round(100 * seconds / seen, 1) if usable else None,
                }
            )
        earlier = [x["percent"] for x in history[1:] if x["percent"] is not None]
        usual = median(earlier) if len(earlier) >= 3 else None
        current = history[0]["percent"]
        flag = False
        if usual is not None and current is not None:
            if key == "apart":
                flag = current >= 50 and current - usual >= 30
            elif key == "resting":
                flag = current >= 70 and current - usual >= 30
            elif key == "walking":
                flag = usual >= 15 and current < usual * 0.5
            else:
                flag = usual >= 5 and current < usual * 0.4
        rows.append(
            {
                "key": key,
                "label": label,
                "history": history,
                "usual": usual,
                "current": current,
                "flag": flag,
                "prior_days": len(earlier),
            }
        )
    return rows


def routine(rows, movement, low, still, feed, feed_drop, laying, laying_drop):
    # Related signs share a domain. Never count walking and inactivity twice.
    domains = {}
    for key, available, changed in (
        ("Movement", movement, low or still),
        ("Feed", feed, feed_drop),
        ("Laying", laying, laying_drop),
    ):
        if available or changed:
            domains[key] = changed
    for row in rows:
        if row["usual"] is None or row["current"] is None:
            continue
        name = {
            "walking": "Movement",
            "resting": "Movement",
            "eating": "Feed",
            "drinking": "Water visits",
            "apart": "Separation",
        }[row["key"]]
        domains[name] = domains.get(name, False) or row["flag"]
    changed = [name for name, flag in domains.items() if flag]
    return {
        "available": list(domains),
        "changed": changed,
        "score": round(100 * (1 - len(changed) / len(domains)))
        if len(domains) >= 2
        else None,
    }
