"""Temporaneo (solo su questo ramo): stampa i testi degli annunci di oggi e prova GitHub Models."""
import json, os, re, requests
import fonti as tf, mail
offerte = mail.dividi(json.load(open("dati/ultima_mail.json"))["offerte"])[0]
for o in offerte:
    d = {"url": o["url"], "titolo": o["titolo"], "azienda": o["azienda"]}
    if "linkedin" not in o["url"]:
        try:
            u = o["url"]
            if "smartrecruiters" in u:
                m = re.search(r"com/([^/]+)/(\d+)", u); d["api"] = tf._json(f"https://api.smartrecruiters.com/v1/companies/{m[1]}/postings/{m[2]}")
            elif "lever.co" in u:
                m = re.search(r"co/([^/]+)/([\w-]+)", u); d["api"] = tf._json(f"https://api.lever.co/v0/postings/{m[1]}/{m[2]}?mode=json")
            elif "greenhouse" in u:
                m = re.search(r"io/([^/]+)/jobs/(\d+)", u); d["api"] = tf._json(f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}?pay_transparency=true")
            elif "recruitee" in u:
                m = re.search(r"//([^.]+)\.recruitee.com/o/(.+)", u); d["api"] = tf._json(f"https://{m[1]}.recruitee.com/api/offers/{m[2]}")
            elif "ashby" in u:
                m = re.search(r"com/([^/]+)/([\w-]+)", u); d["api"] = next(j for j in tf._json(f"https://api.ashbyhq.com/posting-api/job-board/{m[1]}?includeCompensation=true")["jobs"] if j["id"] == m[2])
            else:
                h = tf._get(u).text; d["ld"] = re.findall(r'(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>', h); d["pagina"] = tf._testo(h)
        except Exception as e:
            d["errore"] = repr(e)
    print("TESTI|" + json.dumps(d, ensure_ascii=False))
T = os.environ.get("GITHUB_TOKEN", "")
for nome, url in (("inference", "https://models.github.ai/inference/chat/completions"),):
    r = requests.post(url, headers={"Authorization": f"Bearer {T}"}, timeout=60,
                      json={"model": "openai/gpt-4.1-mini", "messages": [{"role": "user", "content": "Di' solo: ok"}]})
    print("MODELLI|", nome, r.status_code, r.text[:500])
r = requests.get("https://models.github.ai/catalog/models", headers={"Authorization": f"Bearer {T}"}, timeout=60)
print("CATALOGO|", r.status_code, [m.get("id") for m in r.json()] if r.ok else r.text[:300])
