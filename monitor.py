"""Conservative parser for visible, public travel search results.

No hidden APIs, login, CAPTCHA handling, checkout, or publication of raw page text.
Only test pages permitted by robots and applicable terms. Public CI logs contain
aggregate diagnostics and a small sample of public offer facts; no raw text,
private data, session identifiers, or full offer snapshots.
"""
import hashlib
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, date, timezone
from decimal import Decimal
from urllib.parse import urlsplit, parse_qsl
import urllib.request
import urllib.robotparser

from probe import ITAKA_URL, TUI_URL, BEST_REISEN_URL, WAKACJE_URL, ANEX_URL, RAINBOW_URL

UA = "LastMinuteMonitor/0.2 (personal read-only diagnostic)"
URL0 = "https://www.urlop.pl/all-inclusive/?filtr=typ:wypoczynek;transport:samolot;miasto:warszawa,warszawa-modlin,krakow,katowice,rzeszow,radom,lodz,lublin;od:27.12.2026;do:13.01.2027;dlugosc:13,20;bagaz-w-cenie:tak;transfer-w-cenie:tak;wyzywienie:all-inclusive;cena:1,16000"
OASIS_URL = "https://oasis.pl/wyszukanie?transporttypeid=1&regionid=106,24,80&departurenodes=18,45,8,46&adults=2&length=13-99&priceend=25000000&ordername=price__asc&startdate=2026-12-27&enddate=2027-01-13&page=1&numOnPage=30&pricestart=100&maintenanceid=1"
EXIM_URL = "https://www.exim.pl/wyszukanie?ac1=2&ac2=2&d=63486%7C63484%7C63483%7C63865%7C63864%7C64420%7C64425%7C74460%7C220441%7C64144%7C64146%7C64128%7C64140%7C64126%7C64127%7C63765%7C64087%7C64094%7C64089%7C64090%7C64091%7C63871%7C63879%7C63878%7C64246%7C63881%7C63880%7C63725%7C63733%7C63738%7C63982%7C64043%7C64046%7C64077%7C64076&dd=2026-12-27&m=5&nn=14%7C15%7C16%7C17&pt=32500&rd=2027-01-13&to=1862%7C1825%7C4382%7C4378%7C3095%7C3850%7C4380%7C4381&tt=1"
SITES = {
    "itaka": (ITAKA_URL, "a[href*='/wczasy/'], a[href*='/hotel/']", "pending_terms_review"),
    "tui": (TUI_URL, "a[href*='/wypoczynek/'], a[href*='/hotel/']", None),
    "best_reisen": (BEST_REISEN_URL, "a[href*='/wczasy/'], a[href*='/hotel/'], a[href*='/oferta/'], a[href*='/wycieczki/']", None),
    "urlop": (URL0, "a[href*='/wakacje/'], a[href*='/wczasy/'], a[href*='/hotel/'], a[href*='/hotele/'], a[href*='/oferta/']", None),
    "wakacje": (WAKACJE_URL, "", "terms_restricted_use_comparison_provider"),
    "anex": (ANEX_URL, "a[href*='/hotel/'], a[href*='/hotels/'], a[href*='/tour/']", "pending_terms_review"),
    "rainbow": (RAINBOW_URL, "", "robots_disallowed_use_comparison_provider"),
    "oasis": (OASIS_URL, "a[href*=\x27/oferta/\x27]", None),
    "exim": (EXIM_URL, "a[id^=\x27hotel-\x27], a[href*=\x27/kierunki/\x27]", None),
}
PRICE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d{3,6})(?:[,.](\d{2}))?\s*(?:zł|PLN)\b", re.I)
DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{4})\b")
AIRPORT = re.compile(r"\b(KTW|KRK|WAW|WMI|RDO|LCJ|RZE|LUZ|Katowice|Kraków|Warszawa(?:[\s-]+(?:Modlin|Radom))?|Łódź|Rzeszów|Lublin|Radom)\b", re.I)
AI = re.compile(r"\b(?:ultra\s+)?all[ -]inclusive\b", re.I)
PERSON = re.compile(r"(?:/\s*os\.?|za\s+osobę|od\s+osoby|na\s+osobę|cena\s+za\s+osobę|(?:zł|PLN)\s+osoba\b|(?:zł|PLN)\s*/\s*osobę)", re.I)
TOTAL = re.compile(r"(?:za\s+(?:2|4|dwie|cztery)\s+osob|za\s+wszystkich|cena\s+łączna|całkowita\s+cena)", re.I)
EMPTY = re.compile(r"nie znaleziono (?:żadnych )?ofert|brak ofert spełniających|brak wyników wyszukiwania", re.I)
CHALLENGE = re.compile(r"captcha|access denied|verify you are human|potwierdź, że jesteś człowiekiem|403 forbidden", re.I)

def filters_preserved(original, current, extra_keys=()):
    a, b = urlsplit(original), urlsplit(current)
    if a.scheme != b.scheme or a.netloc != b.netloc or a.path.rstrip("/") != b.path.rstrip("/"):
        return False
    wanted = Counter(parse_qsl(a.query, keep_blank_values=True))
    actual = Counter((k,v) for k,v in parse_qsl(b.query, keep_blank_values=True) if k not in extra_keys)
    wanted = Counter((k,v) for k,v in wanted.elements() if k not in extra_keys)
    return wanted == actual

def tui_narrowed(original, current):
    """TUI may remove unavailable destination codes. Keep other filters exact.
    A subset is not full coverage and cannot be compared as full inventory."""
    a,b=urlsplit(original),urlsplit(current)
    if (a.scheme,a.netloc,a.path.rstrip("/"))!=(b.scheme,b.netloc,b.path.rstrip("/")):
        return None
    def split(q):
        pairs=parse_qsl(q,keep_blank_values=True)
        queries=[v for k,v in pairs if k=="q"]
        if len(queries)!=1: return None
        tokens=queries[0].split(":")
        if len(tokens)<4 or tokens[0] or len(tokens[2:])%2: return None
        clauses=list(zip(tokens[2::2],tokens[3::2]))
        return (tokens[1],Counter((k,v) for k,v in pairs if k!="q")),Counter((k,v) for k,v in clauses if k!="c"),Counter(v for k,v in clauses if k=="c")
    x,y=split(a.query),split(b.query)
    if not x or not y or x[:2]!=y[:2] or not y[2] or y[2]-x[2]: return None
    removed=sorted((x[2]-y[2]).elements())
    return removed if removed else None


def day(s):
    try:
        if "-" in s: return date.fromisoformat(s)
        d,m,y = map(int,re.split(r"[./]",s))
        return date(y,m,d)
    except ValueError:
        return None


# Urlop.pl listing dates omit the first year. Resolve it from the explicit
# end year and the actual calendar rollover, never from the runner clock.
SHORT_RANGE = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?\s*[-–—]\s*(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)")
PARTY_COUNT = re.compile(r"za\s+(2|4|dwie|cztery)\s+osob",re.I)
def listed_dates(text):
    match=SHORT_RANGE.search(text)
    if match:
        d1,m1,y1,d2,m2,y2=match.groups()
        try:
            end=date(int(y2),int(m2),int(d2))
            year=int(y1) if y1 else end.year-int((int(m1),int(d1))>(end.month,end.day))
            start=date(year,int(m1),int(d1))
            if start<=end: return [start,end]
        except ValueError: pass
    return list(dict.fromkeys(d for s in DATE.findall(text) if (d:=day(s))))

def party_count(text):
    values={ {"2":2,"dwie":2,"4":4,"cztery":4}[m.casefold()] for m in PARTY_COUNT.findall(text) }
    return next(iter(values)) if len(values)==1 else None

POLISH_MONTHS = {"stycznia":1,"lutego":2,"marca":3,"kwietnia":4,"maja":5,"czerwca":6,"lipca":7,"sierpnia":8,"września":9,"października":10,"listopada":11,"grudnia":12}
EXIM_DATE=re.compile(r"\b(\d{1,2})\s+("+"|".join(POLISH_MONTHS)+r")\s+(\d{4})\b",re.I)
def to_grosz(m):
    return int(Decimal(m.group(1).replace(" ","").replace("\u00a0","").replace("\u202f","")+"."+(m.group(2) or "00"))*100)

def parse_exim(text):
    """Only explicit 4-person price whose two labels agree, with named departure."""
    per=re.search(r"Dorosły\s+od\s+("+PRICE.pattern+r")",text,re.I)
    total=re.search(r"Cena\s+całkowita\s+("+PRICE.pattern+r")",text,re.I)
    if not per or not total: return None
    mp,mt=PRICE.search(per.group(1)),PRICE.search(total.group(1))
    if not mp or not mt: return None
    if to_grosz(mp)*4!=to_grosz(mt): return None
    if not re.search(r"Pokoje:\s*2\s*[×x]",text,re.I): return None
    try:
        dates=list(dict.fromkeys(date(int(y),POLISH_MONTHS[m.casefold()],int(d)) for d,m,y in EXIM_DATE.findall(text)))
    except ValueError: return None
    dep=re.search(r"Wylot\s+z\s+(.+?)\s+Przylot",text,re.I|re.S)
    airports=list(dict.fromkeys(a.casefold() for a in AIRPORT.findall(dep.group(1)))) if dep else []
    return to_grosz(mt),dates,airports

def parse_candidate(row, site):
    text = row.get("text","")
    name = row.get("name","").strip()
    url = row.get("href","")
    if not name or len(name)>160 or not url:
        return None
    # Reject navigation, giant page containers and ambiguous price units.
    if site=="exim":
        parsed=parse_exim(text)
        if not parsed: return None
        amount,dates,airports=parsed
        unit,party_size="party",4
    else:
        prices={to_grosz(m) for m in PRICE.finditer(text)}
        if len(prices)!=1: return None
        amount=prices.pop()
        p,t=bool(PERSON.search(text)),bool(TOTAL.search(text))
        unit="person" if p and not t else "party" if t and not p else "unknown"
        dates=listed_dates(text)
        party_size=party_count(text) if unit=="party" else None
        if unit=="party" and party_size is None: unit="unknown"
        airports=list(dict.fromkeys(a.casefold() for a in AIRPORT.findall(text)))
    full = len(dates)==2 and len(airports)==1 and unit!="unknown" and bool(AI.search(text)) and not re.search(r"\+\s*\d+\s*inn",text,re.I)
    if full:
        start,end=sorted(dates)
        full = date(2026,12,27)<=start and end<=date(2027,1,13) and 13<=(end-start).days+1<=20 and amount <= 800000*(party_size if unit=="party" else 1)
    # Stable identity only for sufficiently specified variants; never infer missing dates.
    key = hashlib.sha256(json.dumps([site,url,name, [d.isoformat() for d in dates],airports,unit,party_size,bool(AI.search(text))],ensure_ascii=False).encode()).hexdigest()
    return {"key":key,"price_grosz":amount,"unit":unit,"party_size":party_size,"complete_fields":bool(full),"name":name,"url":url,"dates":[d.isoformat() for d in dates],"airports":airports,"ai":bool(AI.search(text)),"ambiguous_airport":bool(re.search(r"\+\s*\d+\s*inn",text,re.I))}

def compare(previous, current, complete=False):
    """Do not declare disappeared offers when either observation was partial."""
    prev={x["key"]:x["price_grosz"] for x in previous if x.get("complete_fields")}
    cur={x["key"]:x["price_grosz"] for x in current if x.get("complete_fields")}
    common=prev.keys()&cur.keys()
    return {"price_down":sum(cur[k]<prev[k] for k in common),"price_up":sum(cur[k]>prev[k] for k in common),
            "first_seen":len(cur.keys()-prev.keys()),"missing_confirmed":len(prev.keys()-cur.keys()) if complete else None}

JS = r"""(selector) => {
  const price = /\d[\d\s,.]*\s*(zł|PLN)/i;
  const rows = [];
  const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const anchors = [...document.querySelectorAll(selector), ...document.querySelectorAll('article a[href], [data-testid*="hotel" i] a[href], [class*="offer-card" i] a[href], [class*="hotel-card" i] a[href]')];
  for (const a of new Set(anchors)) {
    if (!visible(a)) continue;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || url.pathname === location.pathname ||
        /(?:rezerwacja|booking|checkout|login|koszyk)/i.test(url.pathname)) continue;
    for (let el=a, i=0; el && i<7; i++, el=el.parentElement) {
      const t=el.innerText||'';
      if (t.length>1200) break;
      if (!price.test(t)) continue;
      const head=el.querySelector('h2,h3,h4,[data-testid*="hotel-name" i],[class*="hotel-name" i]');
      let name=(head?.innerText || a.innerText || a.getAttribute('aria-label') || '').trim();
      if (url.pathname.startsWith('/oferta/') && price.test(name)) name=(name.split(/\n/).map(x=>x.trim()).find(x=>x && !price.test(x))||'');
      if (!name || name.length>160 || price.test(name)) continue;
      if (!head && !url.pathname.startsWith('/oferta/') && i < 6 && el.parentElement && (el.parentElement.innerText||"").length < 1200) continue;
      rows.push({href:url.href,name,text:t}); break;
    }
  }
  return rows.slice(0,100);
}"""


URL_DIAGNOSTICS = r"""() => {
 const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
 const body = document.body.innerText || '';
 const links = [...document.querySelectorAll('a[href*="/wakacje/"]')].filter(visible);
 return {offer_path_links:links.length,
 visible_currency_count:(body.match(/\d[\d \u00a0\u202f,.]*\s*(?:zł|PLN)/gi)||[]).length,
 party_label_count:(body.match(/za\s+2\s+osoby/gi)||[]).length,
 result_count_label:/znaleźliśmy\s+[\d\s]+\s+ofert/i.test(body),
 loading_label:/ładowanie|wyszukiwanie ofert|szukamy ofert/i.test(body),
 visible_busy_elements:[...document.querySelectorAll('[aria-busy="true"],[role="progressbar"]')].filter(visible).length,
 cookie_dialog:[...document.querySelectorAll('[role="dialog"]')].filter(e=>visible(e)&&/cookie|ciastecz|zgod[ay]/i.test(e.innerText||'')).length
 };
}"""


def public_sample(candidates, site, stable, preserved):
    # Minimal public factual sample for this personal search. Drop all query
    # strings, fragments, and any paths with potential personal/session data.
    # This is a listing link, NOT a verified booking link.
    if not (stable and preserved): return []
    host=urlsplit(SITES[site][0]).netloc
    output=[]
    seen=set()
    for x in sorted(candidates.values(), key=lambda x:(not x["complete_fields"],x["price_grosz"])):
        p=urlsplit(x["url"])
        if p.scheme!="https" or p.netloc!=host or p.username or p.password: continue
        if not re.fullmatch(r"/[A-Za-z0-9._~%/-]{1,250}",p.path): continue
        if re.search(r"(?:session|token|login|account|checkout|reservation|rezerwacja|%40|[0-9]{12,})",p.path,re.I): continue
        if not re.fullmatch(r"[\w .&'’(),+\-–]{3,110}",x["name"]): continue
        if re.search(r"\b(?:zaloguj|więcej|sprawdź|rezerwuj|zobacz|wybierz|szczegóły)\b|\b\d{9,}\b",x["name"],re.I): continue
        if x["unit"]=="unknown": continue
        link=p.scheme+"://"+p.netloc+p.path
        k=(x["name"].casefold(),link,tuple(x["dates"]),tuple(x["airports"]),x["price_grosz"],x["unit"])
        if k in seen: continue
        seen.add(k)
        output.append({"name":x["name"],"listing_url":link,"price_grosz":x["price_grosz"],"unit":x["unit"],"party_size":x["party_size"],"dates":x["dates"],"airports":x["airports"],"ai":x["ai"],"ambiguous_airport":x["ambiguous_airport"],"basic_fields_match":x["complete_fields"],"booking_verified":False})
        if len(output)>=10: break
    return output

def robots(url):
    p=urlsplit(url)
    try:
        req=urllib.request.Request(p.scheme+"://"+p.netloc+"/robots.txt",headers={"User-Agent":UA})
        with urllib.request.urlopen(req,timeout=10) as r:
            raw=r.read(100000).decode("utf-8","replace")
        parser=urllib.robotparser.RobotFileParser()
        parser.parse(raw.splitlines())
        return parser.can_fetch(UA,url)
    except Exception:
        return None

def test_site(browser, site, config):
    url, selector, stop = config
    if stop: return {"site":site,"status":stop}
    allowed=robots(url)
    if allowed is not True: return {"site":site,"status":"robots_disallowed" if allowed is False else "robots_unverified"}
    page=browser.new_page(locale="pl-PL",user_agent=UA)
    try:
        response=page.goto(url,wait_until="domcontentloaded",timeout=35000)
        status=response.status if response else None
        if status is None or status>=400: return {"site":site,"status":"http_error","http":status}
        for label in ["Odrzuć wszystkie","Odrzuć","Tylko niezbędne"]:
            button=page.get_by_role("button",name=label,exact=True)
            if button.count() and button.first.is_visible():
                button.first.click(timeout=2000);break
        # Wait for actual cards and stable candidate set, not just a price anywhere.
        old=None; stable=0; rows=[]; explicit_empty=False
        for _ in range(18 if site in ("urlop","exim","oasis") else 10):
            body=page.locator("body").inner_text(timeout=5000)
            if CHALLENGE.search(body): return {"site":site,"status":"access_challenge"}
            explicit_empty=bool(EMPTY.search(body))
            rows=page.evaluate(JS,selector)
            sig=tuple(sorted((r["href"],r["name"],r["text"]) for r in rows))
            stable=stable+1 if sig==old and rows else 0
            old=sig
            if stable>=2 or explicit_empty: break
            if site=="urlop" and _ in (4,8):
                # Normal visible-page scroll only; no hidden endpoints or forced interactions.
                page.evaluate("window.scrollBy(0, Math.max(300, window.innerHeight * 0.8))")
            page.wait_for_timeout(2000)
        preserved=filters_preserved(url,page.url)
        removed_destinations=tui_narrowed(url,page.url) if site=="tui" and not preserved else None
        scope_valid=preserved or bool(removed_destinations)
        candidates={}
        for row in rows:
            x=parse_candidate(row,site)
            if x:candidates[x["key"]]=x
        # No raw offer content in public logs. Candidate facts not confirmed as bookable.
        counts=Counter(x["unit"] for x in candidates.values())
        diag=page.evaluate(URL_DIAGNOSTICS) if site=="urlop" else {}
        return {"site":site,"status":("filters_changed" if not scope_valid else "partial_destination_subset" if removed_destinations else "explicit_empty_unverified" if explicit_empty and not rows else "partial_candidates" if candidates else "unresolved"),
                "http":status,"filters_preserved":preserved,"removed_destination_codes":removed_destinations or [],"stable":stable>=2,"visible_candidates":len(rows),"unique_price_candidates":len(candidates),"complete_field_candidates":sum(x["complete_fields"] for x in candidates.values()),"price_units":dict(counts),"coverage":"first_page_only","can_compare_full_inventory":False,"diagnostics":diag,"public_sample":public_sample(candidates,site,stable>=2,scope_valid)}
    except Exception as exc:
        return {"site":site,"status":"browser_error","error_type":type(exc).__name__}
    finally: page.close()

def self_test():
    assert filters_preserved("https://x.test/a?x=1&x=2&z=", "https://x.test/a?x=2&z=&x=1")
    assert not filters_preserved("https://x.test/a?x=1&x=1","https://x.test/a?x=1")
    assert not filters_preserved("https://x.test/a?x=1","https://x.test/a?x=1&x=2")
    row={"name":"Test Hotel","href":"https://example.test/hotel/a","text":"Test Hotel 29.12.2026 – 12.01.2027 KTW All Inclusive 4 320 zł/os."}
    a=parse_candidate(row,"test")
    assert a and a["price_grosz"]==432000 and a["complete_fields"] and a["unit"]=="person"
    b=parse_candidate({**row,"text":row["text"].replace("4 320","4 100")},"test")
    assert a["key"]==b["key"] and compare([a],[b])["price_down"]==1
    assert compare([a],[])["missing_confirmed"] is None
    assert parse_candidate({**row,"text":row["text"]+" 5 000 zł"},"test") is None
    assert not parse_candidate({**row,"text":row["text"].replace("/os.","")},"test")["complete_fields"]
    sample={"name":"Test Hotel","href":"https://example.test/wakacje/test/offer","text":"29.12 - 12.01.2027 (15 dni / 14 noclegów) wylot z: Katowice wyżywienie: all inclusive od 8 640 zł za 2 osoby"}
    u=parse_candidate(sample,"urlop")
    assert u and u["price_grosz"]==864000 and u["party_size"]==2 and u["complete_fields"]
    assert listed_dates(sample["text"])==[date(2026,12,29),date(2027,1,12)]
    assert not parse_candidate({**sample,"text":sample["text"].replace("Katowice","Katowice (+ 6 inne)")},"urlop")["complete_fields"]
    assert not parse_candidate({**sample,"text":sample["text"].replace("za 2 osoby","za wszystkich")},"urlop")["complete_fields"]
    assert parse_candidate({**row,"text":row["text"].replace("zł/os.","zł osoba")},"tui")["unit"]=="person"
    t0="https://x.test/a?q=:price:a:KTW:c:RMF:c:DAD:board:AI&fullPrice=false"
    t1="https://x.test/a?q=:price:a:KTW:c:RMF:board:AI&fullPrice=false"
    assert tui_narrowed(t0,t1)==["DAD"]
    assert tui_narrowed(t0,t1.replace("KTW","WAW")) is None
    x=parse_candidate({"name":"Example","href":"https://example.test/kierunki/example","text":"Od 29 grudnia 2026 Do 12 stycznia 2027 14 nocy Pokoje: 2× STANDARD DOUBLE ROOM Wyżywienie: All inclusive Wylot z Katowice Przylot do Marsa Alam Dorosły od 4 429 zł Cena całkowita 17 716 zł"},"exim")
    assert x and x["price_grosz"]==1771600 and x["party_size"]==4 and x["complete_fields"]
    assert parse_exim("Pokoje: 2× STD Dorosły od 4 429 zł Cena całkowita 17 717 zł") is None
    x=parse_candidate({"name":"Example","href":"https://example.test/oferta/example","text":"30.12.2026 - 13.01.2027 Warszawa Modlin All Inclusive od 4000 PLN / za osobę"},"oasis")
    assert x and x["unit"]=="person" and x["complete_fields"] and x["airports"]==["warszawa modlin"]
    print("SELF_TEST_OK")

if __name__=="__main__":
    self_test()
    if "--self-test" not in sys.argv:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True)
            try:
                for site, config in SITES.items():
                    result=test_site(b,site,config)
                    print("MONITOR_RESULT "+json.dumps({"time":datetime.now(timezone.utc).isoformat(),**result},ensure_ascii=False),flush=True)
            finally: b.close()
