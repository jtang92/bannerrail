#!/usr/bin/env python3
"""
Daily banner refresh for Banner Rail.

Calls the Claude API (with the web_search tool) to research current and
leaked/suspected gacha banners for the games already listed in
data/banners.json, then overwrites that file with fresh JSON.

Requires: ANTHROPIC_API_KEY environment variable (a real Anthropic API key
from console.anthropic.com — this is separate from a claude.ai login).
"""

import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import anthropic

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = REPO_ROOT / "data" / "banners.json"
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")


def load_current():
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def build_prompt(current):
    games = current["games"]
    game_list = "\n".join(f'- id="{g["id"]}", name="{g["name"]}"' for g in games)
    today = date.today().isoformat()

    return f"""Today's date is {today}.

You maintain a banner/event calendar for these gacha games:
{game_list}

Search the web for each game's CURRENT and NEXT/UPCOMING gacha banners
(character or unit banners — skip weapon-only or cosmetic banners), plus
any credible LEAKED or predicted future banners that haven't been officially
confirmed yet. Use recent sources (community wikis and trackers like
prydwen.gg, game8.co, pcgamer.com banner trackers, or official posts are
good; note when something is a leak vs. official).

Return ONLY a single JSON object, no prose, no markdown fences, matching
exactly this shape:

{{
  "updated_at": "{today}",
  "games": [ {{ "id": "...", "name": "...", "color": "#RRGGBB" }}, ... ],
  "banners": [
    {{
      "id": "short-unique-id",
      "gameId": "must match one of the game ids above",
      "title": "Banner name / featured character(s)",
      "start": "YYYY-MM-DD",
      "end": "YYYY-MM-DD",
      "confirmed": true or false
    }},
    ...
  ]
}}

Rules:
- Keep the "games" array identical to the list above (same ids, names,
  and colors — carry the colors over from the current data file below).
- Include roughly 2-5 banners per game: what's currently live, what's
  confirmed next, and 1-2 leaked/predicted banners further out.
- Set "confirmed": false for anything sourced from leaks/predictions rather
  than an official announcement. Say so in the title too, e.g. "(leak)".
- Dates are your best sourced estimate — if a leaked banner's exact dates
  aren't known, estimate based on the game's normal patch cadence and still
  mark it confirmed:false.
- Output valid JSON and nothing else.

Current data file for reference (carry over colors, ids, and anything still
accurate):
{json.dumps(current, indent=2)}
"""


def extract_json(text):
    text = text.strip()
    # Strip markdown code fences if the model added them anyway.
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        sys.exit(1)

    current = load_current()
    prompt = build_prompt(current)

    client = anthropic.Anthropic(api_key=api_key)

    response = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        tools=[{"type": "web_search_20250305", "name": "web_search"}],
        messages=[{"role": "user", "content": prompt}],
    )

    # Concatenate all text blocks in the final response (tool calls happen
    # server-side and are already resolved into the response content).
    text_parts = [block.text for block in response.content if block.type == "text"]
    full_text = "\n".join(text_parts)

    try:
        new_data = extract_json(full_text)
    except Exception as e:
        print("ERROR: could not parse JSON from model output:", e, file=sys.stderr)
        print("--- raw output ---", file=sys.stderr)
        print(full_text, file=sys.stderr)
        sys.exit(1)

    # Basic shape validation before we overwrite anything.
    if not isinstance(new_data.get("games"), list) or not isinstance(new_data.get("banners"), list):
        print("ERROR: model output missing games/banners arrays.", file=sys.stderr)
        sys.exit(1)

    new_data.setdefault("updated_at", datetime.now(timezone.utc).date().isoformat())

    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(new_data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"Wrote {len(new_data['banners'])} banners across {len(new_data['games'])} games to {DATA_PATH}")


if __name__ == "__main__":
    main()
