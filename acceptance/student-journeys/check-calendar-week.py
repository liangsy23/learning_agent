"""Alternate class weeks spanning a clock change; reschedule one holiday and cancel one class."""
from argparse import ArgumentParser
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from journey_client import api, output_directory, save, session


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    out = output_directory(args.run_id)
    zone, viewer = ZoneInfo("America/New_York"), ZoneInfo("Asia/Shanghai")
    # Fixture dates span the US clock change; the school's closure is a simulated event.
    start = datetime(2026, 3, 2, 9, tzinfo=zone)
    report = {"checks": []}

    def check(name, result):
        report["checks"].append({"name": name, "passed": bool(result)})
        save(out/"result.json", report)
        assert result, name

    with session(account_index=1) as student:
        base = {"term": args.run_id, "starts": start.isoformat(), "ends": (start+timedelta(hours=1)).isoformat(),
                "timezone": zone.key, "weeks": 5, "first_week": 1}
        for pattern in ("odd", "even"):
            body = {**base, "course": "实验 " + pattern, "week_pattern": pattern}
            check("created " + pattern, api(student,"POST","classroom/schedule", json=body)["created"] ==
                  (3 if pattern == "odd" else 2))

        def lessons():
            return [row for row in api(student,"GET","classroom/lessons") if row["term"]==args.run_id]

        rows = lessons()
        report["original"] = [{k:r[k] for k in ("id","starts","ends","course","teaching_week")} for r in rows]
        check("parity against teaching week",
              [(r["teaching_week"], r["week_pattern"]) for r in rows] == [(1,"odd"),(2,"even"),(3,"odd"),(4,"even"),(5,"odd")])
        check("09:00 campus time across clock change", all(datetime.fromtimestamp(r["starts"],zone).hour == 9 for r in rows))
        check("China sees the corresponding change", [datetime.fromtimestamp(r["starts"],viewer).hour for r in rows]==[22,21,21,21,21])
        moved, removed = rows[1:3]
        saturday = datetime.fromtimestamp(moved["starts"],zone) + timedelta(days=5)
        body = {"starts":saturday.isoformat(), "ends":(saturday+timedelta(hours=1)).isoformat(), "location":"补课实验室"}
        api(student,"PUT","classroom/lessons/"+moved["id"],json=body)
        api(student,"PUT","classroom/lessons/"+moved["id"],json=body)
        api(student,"DELETE","classroom/lessons/"+removed["id"])
        after = lessons()
        current = next(r for r in after if r["id"]==moved["id"])
        check("holiday move retains ID and happens exactly once", current["starts"]==int(saturday.timestamp()) and
              current["revision"]==moved["revision"]+1 and sum(r["starts"]==current["starts"] for r in after)==1)
        check("old holiday and cancelled class have no active lesson",
              not any(r["starts"] in {moved["starts"],removed["starts"]} and not r["cancelled"] for r in after))
        check("other weeks remain in place",{r["id"]:r["starts"] for r in (rows[0],*rows[3:])}
              =={r["id"]:r["starts"] for r in after if r["id"] not in {moved["id"],removed["id"]}})
        report["moved_to"] = saturday.isoformat()
        save(out/"result.json", report)


if __name__ == "__main__":
    main()
