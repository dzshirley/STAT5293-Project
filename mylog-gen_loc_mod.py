import hashlib
import ipaddress
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import geoip2.database
from geoip2.errors import AddressNotFoundError

seed_val = "2596"
log_lines = 60000
start = datetime(2026, 11, 17, tzinfo=timezone.utc)
end = start + timedelta(weeks=4)
ipAddress = "127.0.0.1"
folder = Path(__file__).resolve().parent
outFileName = folder / "reproduced.log"

iPhone = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_2 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"
Android = "Mozilla/5.0 (Android 12.0; Mobile; rv:109.0) Gecko/109.0 Firefox/109.0"
Windows = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 12_6) AppleWebKit/605.1.15 Safari/605.1.15"
ualist_new = [iPhone, Android, Windows, mac]


def get_rtime(rng):
    latest_start = end - timedelta(minutes=15)
    seconds = int((latest_start - start).total_seconds())
    return start + timedelta(seconds=rng.randint(0, seconds))


def get_location(reader, rng):
    for _ in range(10000):
        address = ipaddress.IPv4Address(rng.getrandbits(32))
        if not address.is_global:
            continue
        ip = str(address)
        try:
            response = reader.city(ip)
        except AddressNotFoundError:
            continue
        geo_country = response.country.iso_code
        geo_region = response.subdivisions.most_specific.name
        geo_city = response.city.name
        geo_lat = response.location.latitude
        geo_long = response.location.longitude
        if not geo_country or not geo_city or geo_lat is None or geo_long is None:
            continue
        if -90 <= geo_lat <= 90 and -180 <= geo_long <= 180:
            return ip, dict(
                country=geo_country, region=geo_region, city=geo_city, lat=geo_lat, lon=geo_long
            )
    raise RuntimeError("No usable GeoLite2 location after 10,000 attempts")


def get_requests(rng):
    requests = ["/cafe"]
    Step2 = rng.random() < 0.5
    if Step2:
        requests.append("/cafe/menu.php")
        Step3 = rng.random() < 0.5
        if Step3:
            requests.append("/cafe/processOrder.php")
            Step4 = rng.random() < 0.5
            if Step4:
                requests.append("/cafe/processOrder.php")
    return requests


def generate_log(reader):
    rng = random.Random(seed_val)
    run_id = hashlib.sha256(
        f"{seed_val}|{start.isoformat()}|{end.isoformat()}".encode()
    ).hexdigest()[:16]
    records = []
    session = 0
    while len(records) < log_lines:
        session += 1
        session_id = f"{run_id}-{session:08d}"
        ip, location = get_location(reader, rng)
        dt = get_rtime(rng)
        useragent = rng.choices(ualist_new, weights=[0.4, 0.3, 0.2, 0.1])[0]
        requests = get_requests(rng)
        for step, uri in enumerate(requests[: log_lines - len(records)], 1):
            if step > 1:
                dt += timedelta(seconds=rng.randint(1, 300))
            fn = "/var/www/html/cafe" if step == 1 else "proxy:fcgi://localhost/var/www/html" + uri
            vrb = "GET" if step <= 2 else "POST"
            referer = "-"
            if step == 2:
                referer = f"http://{ipAddress}/cafe"
            elif step >= 3:
                referer = f"http://{ipAddress}/cafe/menu.php"
            records.append(
                {
                    "time": dt.isoformat().replace("+00:00", "Z"),
                    "process": str(max(1, round(rng.gauss(5000, 50)))),
                    "filename": fn,
                    "remoteIP": ip,
                    "host": ipAddress,
                    "request": uri,
                    "query": "",
                    "method": vrb,
                    "status": "200",
                    "useragent": useragent,
                    "referer": referer,
                    **location,
                    "session_id": session_id,
                    "event_id": f"{session_id}-{step}",
                    "synthetic": True,
                }
            )
    records.sort(key=lambda row: (row["time"], row["event_id"]))
    return records


def main():
    with geoip2.database.Reader(str(folder / "GeoLite2-City.mmdb")) as reader:
        records = generate_log(reader)
    with outFileName.open("x", encoding="utf-8", newline="\n") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
