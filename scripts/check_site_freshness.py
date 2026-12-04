"""Check the public schedule timestamp independently of the collection Mac."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SCHEDULE = "https://csmpa.cn/data/upcoming.json"
MAX_AGE = timedelta(hours=6, minutes=30)


def schedule_age(feed, now: datetime) -> timedelta:
    generated = datetime.fromisoformat(feed["generated_at"].replace("Z", "+00:00"))
    if not isinstance(feed["matches"], list) or generated.tzinfo is None:
        raise ValueError("Malformed schedule feed")
    age = now - generated
    if age < timedelta(minutes=-5):
        raise ValueError("The schedule timestamp is in the future")
    return age


def read_schedule(url: str):
    separator = "&" if "?" in url else "?"
    for attempt in range(3):
        nonce = int(datetime.now(timezone.utc).timestamp())
        request = Request(f"{url}{separator}health={nonce}", headers={"Cache-Control": "no-cache"})
        try:
            with urlopen(request, timeout=25) as response:
                return json.load(response)
        except (URLError, TimeoutError) as error:
            if attempt == 2 or isinstance(error, HTTPError) and error.code < 500:
                raise
            sleep(5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=SCHEDULE)
    args = parser.parse_args()
    feed = read_schedule(args.url)
    age = schedule_age(feed, datetime.now(timezone.utc))
    message = f"Public schedule last generated at {feed['generated_at']} ({age.total_seconds() / 3600:.2f} hours ago)"
    if age > MAX_AGE:
        raise SystemExit(message + ". Two scheduled updates may have failed.")
    print(message)


if __name__ == "__main__":
    main()
