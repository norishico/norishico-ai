"""Exit 0 if today has JRA races per this_week_races.json (race 'date' field), 1 if not.
Fail-open: any error / missing file -> exit 0 (run the pipeline anyway).
Used by scripts/mc_keiba_generate.bat so the task can fire daily and self-skip non-race days."""
import json, sys, datetime
from pathlib import Path

def main():
    today = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
    # Sat/Sun always run (preserves the old SAT+SUN behaviour; never regress on weekends)
    if datetime.date.fromisoformat(today).weekday() >= 5:
        print(f"is_race_day: {today} is a weekend; run")
        return 0
    try:
        races = json.loads((Path(__file__).parent / "this_week_races.json").read_text(encoding="utf-8"))
        dates = {r.get("date") for r in races}
    except Exception as e:
        print(f"is_race_day: cannot read calendar ({e}); fail-open")
        return 0
    if today in dates:
        print(f"is_race_day: {today} is a race day ({len([r for r in races if r.get('date') == today])}R)")
        return 0
    print(f"is_race_day: {today} not in {sorted(d for d in dates if d)}; skip")
    return 1

if __name__ == "__main__":
    sys.exit(main())
