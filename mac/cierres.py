"""Resume los informes de cierre de macOS de la app (solo se usa al compilar)."""
import glob
import json
import os

for r in sorted(glob.glob(os.path.expanduser("~/Library/Logs/DiagnosticReports/python3.13*.ips")))[-3:]:
    try:
        with open(r, encoding="utf-8") as f:
            f.readline()
            d = json.load(f)
        im = d["usedImages"]
        print("CIERRE", os.path.basename(r), d.get("exception"), str(d.get("asi"))[:300])
        for h in d["threads"]:
            if h.get("triggered"):
                print("  hilo:", h.get("name") or h.get("queue"))
                for c in h["frames"][:45]:
                    print("   ", im[c["imageIndex"]].get("name"), c.get("symbol", hex(c["imageOffset"])))
    except Exception as e:
        print(r, "no se pudo leer:", e)
