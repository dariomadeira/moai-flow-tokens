#!/usr/bin/env python3
"""Chequeo de salud del cache de tokens Flow.

Falla (exit 1) si:
  - tokens.txt no tiene tokens vigentes, o
  - al token que mas dura le quedan menos de MIN_HOURS horas, o
  - tokens.json no se actualizo en las ultimas MAX_STALE_H horas.
"""
import json, os, sys, time, urllib.request

RAW = "https://raw.githubusercontent.com/dariomadeira/moai-flow-tokens/main"
MIN_HOURS = float(os.environ.get("MIN_HOURS", "12"))
MAX_STALE_H = float(os.environ.get("MAX_STALE_H", "26"))
UA = {"User-Agent": "moai-flow-tokens-health/1.0"}

def get(url):
    req = urllib.request.Request(url + "?t=" + str(int(time.time())), headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")

def main():
    now = int(time.time())
    out = {"now": now, "tokens": 0, "min_hours": None, "updated_age_h": None}
    try:
        txt = get(RAW + "/tokens.txt")
    except Exception as e:
        out["error"] = "tokens.txt: %s" % e
        print(json.dumps(out))
        return 1
    exps = []
    for line in txt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) != 3:
            continue
        try:
            exp = int(parts[2])
        except ValueError:
            continue
        if exp > now:
            exps.append(exp)
    out["tokens"] = len(exps)
    if exps:
        out["min_hours"] = round((max(exps) - now) / 3600.0, 1)
    try:
        doc = json.loads(get(RAW + "/tokens.json"))
        updated = int(doc.get("updated") or 0)
        out["updated_age_h"] = round((now - updated) / 3600.0, 1)
    except Exception as e:
        out["error"] = "tokens.json: %s" % e
        print(json.dumps(out))
        return 1
    bad = []
    if out["tokens"] == 0:
        bad.append("no hay tokens vigentes")
    elif out["min_hours"] is not None and out["min_hours"] < MIN_HOURS:
        bad.append("al mejor token le quedan %.1f h (minimo %.0f h)" % (out["min_hours"], MIN_HOURS))
    if out["updated_age_h"] is not None and out["updated_age_h"] > MAX_STALE_H:
        bad.append("tokens.json tiene %.1f h sin refrescarse (maximo %.0f h)" % (out["updated_age_h"], MAX_STALE_H))
    out["ok"] = not bad
    out["problems"] = bad
    print(json.dumps(out))
    return 0 if not bad else 1

if __name__ == "__main__":
    sys.exit(main())
