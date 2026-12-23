"""Measures how fast the garment, the room and the sketch react in the demonstration scenarios.

    python benchmarks/response_test.py

Start the system first (docker compose up), wait two minutes, and do not use the interface meanwhile.
Writes benchmarks/results/response.csv (seconds from pressing the button to each new state) and
benchmarks/results/small_sketch.csv (windows counted with an accepted error of 0.05).
"""
import csv
import json
import os
import time
import urllib.request
from pathlib import Path

from pymongo import MongoClient

WEB = os.getenv("WEB_URL", "http://localhost:8090")
db = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27018"))["sea_within"]
results = Path(__file__).parent / "results"


def post(path: str, body: dict) -> None:
    urllib.request.urlopen(urllib.request.Request(
        WEB + path, json.dumps(body).encode(), {"Content-Type": "application/json"}))


def state(target: str) -> str:
    return db.design_commands.find_one({"_id": target})["state"]


def save(name: str, rows: list[dict]) -> None:
    with open(results / name, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def follow(kind: str, target: str, goal: str) -> dict:
    """Presses a button and notes when the first change and the goal are reached."""
    key = f"{'garment' if kind == 'activation' else 'interior'}:{target}"
    before = state(key)
    began, first = time.time(), None
    post("/api/scenario", {"kind": kind, "target": target})
    while time.time() - began < 60:
        now = state(key)
        if first is None and now != before:
            first = round(time.time() - began, 1)
        if goal in now:
            return {"scenario": kind, "target": target, "state_before": before, "first_change_s": first,
                    "goal": goal, "goal_s": round(time.time() - began, 1)}
        time.sleep(0.2)
    return {"scenario": kind, "target": target, "state_before": before, "first_change_s": first, "goal": goal, "goal_s": ""}


# Scenario 1: only wearers who start at the lowest level, so that both thresholds are crossed.
calm = [d["_id"] for d in db.devices.find().sort("_id") if state(f"garment:{d['_id']}") == "soft_blue"][:5]
rows = [follow("activation", d, "bright_purple") for d in calm]
# Scenario 2: the zone with the fewest people.
quiet = min((db.space_conditions.find_one({"zone_id": z["_id"], "readings": {"$gte": 5}}, sort=[("window_start", -1)])["occupancy"]["avg"]
             / z["capacity"], z["_id"]) for z in db.zones.find())[1]
rows.append(follow("surge", quiet, "luminous_surge"))
rows.append(follow("surge", quiet, "boost"))
save("response.csv", rows)

# Scenario 3: a sketch with 55 columns.
began = time.time()
post("/api/settings", {"epsilon": 0.05})
time.sleep(110)
audits = db.sketch_audits.find({"sketch.epsilon": 0.05, "_id": {"$gte": (began - 70) * 1000}}).sort("_id", 1)
save("small_sketch.csv", [{"window_events": a["total_events"], "overcount_pct": round(a["overcount_pct"], 1),
                           "true_top10_found": a["same_top10"],
                           "listed_with_under_10_events": sum(r["exact"] < 10 for r in a["rows"])} for a in audits])
post("/api/settings", {"epsilon": 0.001})
for name in ("response.csv", "small_sketch.csv"):
    print((results / name).read_text())
