"""Read-only public search page diagnostic; no booking or publication of offer data."""
import json, re, urllib.request, urllib.robotparser
from datetime import datetime, timezone
from urllib.parse import urlsplit, parse_qsl
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

ITAKA_URL = "https://www.itaka.pl/all-inclusive/?departuresByPlane=WAW%2CKTW%2CWRO%2CPOZ%2CGDN%2CKRK%2CWMI%2CBER%2CPRG&destinations=dominikana%2Cwyspy-kanaryjskie%2Cwyspy-zielonego-przyladka%2Cwyspy-swietego-tomasza-i-ksiazeca&dateFrom=26.12.2026&dateTo=13.01.2027&adults%5B0%5D=2&durationMin=15"
TUI_URL = "https://www.tui.pl/wypoczynek/wyniki-wyszukiwania-samolot?q=%3Aprice%3AbyPlane%3AT%3Aa%3AKTW%3Aa%3AKRK%3Aa%3AWAW%3AdF%3A13%3AdT%3A17%3AstartDate%3A27.12.2026%3AendDate%3A30.12.2026%3ActAdult%3A2%3ActChild%3A0%3Aroom%3A2%3Ac%3APOP%3Ac%3APUJ%3Ac%3ARMF%3Ac%3ADPS%3Ac%3AMBA%3Ac%3AMLE%3Ac%3AMRU%3Ac%3ACUN%3Ac%3AME%3Ac%3APRI%3Ac%3ASEZ%3Ac%3ASIN%3Ac%3ABKK%3Ac%3AKBV%3Ac%3AHKT%3Ac%3ADAD%3Ac%3ASGN%3Ac%3AVN%3Ac%3ALPA%3Ac%3AZNZ%3Aboard%3AGT06-AI%2520GT06-XX%2520GT06-AIP%3AminHotelCategory%3AdefaultHotelCategory%3AtripAdvisorRating%3AdefaultTripAdvisorRating%3Abeach_distance%3AdefaultBeachDistance%3AflightDuration%3AdefaultFlightDuration%3AtripType%3AWS&fullPrice=false"
UA = "LastMinuteMonitor/0.1 (personal read-only diagnostic)"

def report(**data):
    print(json.dumps({"checked_utc": datetime.now(timezone.utc).isoformat(), **data}, ensure_ascii=False))

def main(URL):
    parts = urlsplit(URL)
    print(json.dumps({"site": parts.netloc}, ensure_ascii=False))
    try:
        req = urllib.request.Request(parts.scheme + "://" + parts.netloc + "/robots.txt", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as response:
            rules = response.read(100000).decode("utf-8", "replace")
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(rules.splitlines())
        if not parser.can_fetch(UA, URL):
            report(status="robots_disallowed")
            return
    except Exception as exc:
        report(status="robots_unverified", error_type=type(exc).__name__)
        return
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(locale="pl-PL", user_agent=UA)
            response = page.goto(URL, wait_until="domcontentloaded", timeout=35000)
            code = response.status if response else None
            if code is None or code >= 400:
                report(status="http_error", http_status=code)
                return
            for label in ["Odrzuć wszystkie", "Odrzuć", "Tylko niezbędne"]:
                button = page.get_by_role("button", name=label, exact=True)
                if button.count() and button.first.is_visible():
                    button.first.click(timeout=2000)
                    break
            try:
                page.wait_for_function(r"/\d[\d\s,.]*\s*(zł|PLN)/i.test(document.body.innerText)", timeout=15000)
            except PWTimeout:
                pass
            body = page.locator("body").inner_text(timeout=5000)
            if re.search(r"captcha|access denied|verify you are human|potwierdź, że jesteś człowiekiem|403 forbidden", body, re.I):
                report(status="access_challenge", http_status=code)
                return
            current = urlsplit(page.url)
            wanted = dict(parse_qsl(parts.query))
            actual = dict(parse_qsl(current.query))
            preserved = current.netloc == parts.netloc and current.path.rstrip("/") == parts.path.rstrip("/") and all(actual.get(k) == v for k,v in wanted.items())
            stats = page.evaluate(r"""() => {
                const found = new Set();
                for (const a of document.querySelectorAll('a[href]')) {
                    const path = new URL(a.href, location.href).pathname;
                    if (!/\/(?:wczasy|hotel|hotele|oferta|wycieczki|wypoczynek)\//i.test(path) || !a.getClientRects().length) continue;
                    let el = a;
                    for (let i=0; el && i<6; i++, el=el.parentElement) {
                        const t = el.innerText || '';
                        if (t.length > 1500) break;
                        if (/\d[\d\s,.]*\s*(zł|PLN)/i.test(t)) {found.add(path); break;}
                    }
                }
                return {priced_hotel_links: found.size};
            }""")
            report(status="candidate_results" if preserved and stats["priced_hotel_links"] else "no_confirmed_results", http_status=code, filters_preserved=preserved, **stats)
        except Exception as exc:
            report(status="browser_error", error_type=type(exc).__name__)
        finally:
            browser.close()

if __name__ == "__main__":
    for target in [ITAKA_URL, "https://www.urlop.pl/all-inclusive/?filtr=typ:wypoczynek;transport:samolot;miasto:warszawa,warszawa-modlin,krakow,katowice,rzeszow,radom,lodz,lublin;od:27.12.2026;do:14.01.2027;dlugosc:14,18;bagaz-w-cenie:tak;transfer-w-cenie:tak;wyzywienie:all-inclusive;cena:1,16000", TUI_URL]:
        main(target)
