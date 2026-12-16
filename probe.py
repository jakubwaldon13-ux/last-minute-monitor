"""Read-only public search page diagnostic; no booking or publication of offer data."""
import json, re, urllib.request, urllib.robotparser
from datetime import datetime, timezone
from urllib.parse import urlsplit, parse_qsl
from collections import Counter
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

ITAKA_URL = "https://www.itaka.pl/all-inclusive/?departuresByPlane=WAW%2CKTW%2CWRO%2CPOZ%2CGDN%2CKRK%2CWMI%2CBER%2CPRG&destinations=dominikana%2Cwyspy-kanaryjskie%2Cwyspy-zielonego-przyladka%2Cwyspy-swietego-tomasza-i-ksiazeca&dateFrom=26.12.2026&dateTo=13.01.2027&adults%5B0%5D=2&durationMin=15"
TUI_URL = "https://www.tui.pl/wypoczynek/wyniki-wyszukiwania-samolot?q=%3Aprice%3AbyPlane%3AT%3Aa%3AKTW%3Aa%3AKRK%3Aa%3AWAW%3AdF%3A13%3AdT%3A17%3AstartDate%3A27.12.2026%3AendDate%3A30.12.2026%3ActAdult%3A2%3ActChild%3A0%3Aroom%3A2%3Ac%3APOP%3Ac%3APUJ%3Ac%3ARMF%3Ac%3ADPS%3Ac%3AMBA%3Ac%3AMLE%3Ac%3AMRU%3Ac%3ACUN%3Ac%3AME%3Ac%3APRI%3Ac%3ASEZ%3Ac%3ASIN%3Ac%3ABKK%3Ac%3AKBV%3Ac%3AHKT%3Ac%3ADAD%3Ac%3ASGN%3Ac%3AVN%3Ac%3ALPA%3Ac%3AZNZ%3Aboard%3AGT06-AI%2520GT06-XX%2520GT06-AIP%3AminHotelCategory%3AdefaultHotelCategory%3AtripAdvisorRating%3AdefaultTripAdvisorRating%3Abeach_distance%3AdefaultBeachDistance%3AflightDuration%3AdefaultFlightDuration%3AtripType%3AWS&fullPrice=false"
BEST_REISEN_URL = "https://bestreisengroup.pl/wyniki-wyszukiwania?regions=41%2C100%2C25%2C40%2C38%2C39%2C57%2C8541%2C8548%2C152%2C58%2C101%2C8621%2C8647%2C8770%2C8767%2C99%2C8769%2C8768%2C8535%2C217%2C54%2C8540%2C53%2C24%2C52%2C64%2C8780%2C8543%2C8545%2C8542%2C56%2C29%2C51%2C8531%2C50%2C48%2C47%2C1782%2C46%2C8817%2C8536%2C8662%2C44%2C23%2C43%2C42%2C8716%2C8673%2C8671%2C309%2C8809%2C270%2C8760%2C239%2C885%2C8554%2C8795%2C8553%2C104%2C3&departurenodes=120%2C13%2C168%2C17%2C123%2C36%2C14%2C243&startdate=2026-12-27&startdateto=2027-01-13&adults=2&infants=&transporttypeid=1&priceStart=0&priceEnd=10000&length=13&maintenance=1"
WAKACJE_URL = "https://www.wakacje.pl/wczasy/marsa-el-alam,sharm-el-sheikh,gran-canaria,andora,angola,antyle-holenderskie,aruba,australia,bahamy,barbados,curacao,dominikana,emiraty-arabskie,filipiny,gambia,indie,indonezja,jamajka,kenia,kolumbia,kostaryka,madagaskar,malediwy,malezja,maroko,martynika,mauritius,meksyk,oman,panama,polinezja-francuska,republika-poludniowej-afryki,reunion,rwanda,saint-lucia,saint-martin,samoa,senegal,seszele,singapur,sint-maarten,sri-lanka,stany-zjednoczone-ameryki,tajlandia,tanzania,uganda,wenezuela,wietnam,wyspy-cooka,wyspy-zielonego-przyladka/?od-2026-12-26,do-2027-01-13,13-19-dni,do-16000zl,samolotem,all-inclusive,z-katowic,z-krakowa,z-lublina,z-lodzi,z-rzeszowa,z-warszawy,z-warszawy-radom,ocena-malejaco&src=fromSearch"
ANEX_URL = "https://anextour.com.pl/search/tours?ADULT=2&CHILD=0&CURRENCY=4&PARTITION_PRICE=&PRICE_PAGE=1&RECONPAGE=40&REGULAR=True&SORT_TYPE=0&STATEINC=10&THE_BEST_AT_TOP=True&TOWNFROM=katowice&CHARTER=True&FILTER=1&FREIGHT=1&NIGHTMIN=14&CHILDAviaChild=0&CHILDAviaInfant=0&CHECKIN_BEG=20261227&CHECKIN_END=20261230&NIGHTMAX=20&MOMENT_CONFIRM=0&TOWNTO=2039%2C3886%2C3884%2C3887%2C3888%2C1232%2C2660%2C2656%2C2657%2C2619%2C1243%2C2662%2C2661%2C2658%2C1178&MEALLIST=3%2C10%2C13%2C8%2C12"
# Rainbow uses synthetic dates for the same adult age; no supplied birth dates in public repo.
RAINBOW_URL = "https://r.pl/szukaj?wyzywienia=all-inclusive&dlugoscPobytu=14-17&dlugoscPobytu.od=&dlugoscPobytu.do=&cena=avg&cena.od=&cena.do=&ocenaKlientow=*-*&odlegloscLotnisko=*-*&promocja=last-minute&wybraneDokad=afryka:mauritius&wybraneDokad=azja:uzbekistan&wybraneDokad=azja:wietnam&wybraneDokad=australia-i-oceania:australia&wybraneDokad=ameryka-srodkowa:st-vincent&wybraneDokad=bliski-wschod:katar&wybraneDokad=afryka:mauretania&wybraneDokad=azja:brunei&wybraneDokad=ameryka-poludniowa:urugwaj&wybraneDokad=ameryka-srodkowa:bahamy&wybraneDokad=ameryka-polnocna:stany-zjednoczone&wybraneDokad=ameryka-polnocna:meksyk&wybraneDokad=azja:malediwy&wybraneDokad=ameryka-poludniowa:paragwaj&wybraneDokad=ameryka-srodkowa:barbados&wybraneDokad=azja:nepal&wybraneDokad=azja:sri-lanka&wybraneDokad=azja:malezja&wybraneDokad=ameryka-srodkowa:gwatemala&wybraneDokad=azja:mongolia&wybraneDokad=ameryka-poludniowa:ekwador&wybraneDokad=ameryka-poludniowa:wenezuela&wybraneDokad=azja:indie&wybraneDokad=ameryka-poludniowa:argentyna&wybraneDokad=ameryka-srodkowa:panama&wybraneDokad=ameryka-srodkowa:belize&wybraneDokad=ameryka-srodkowa:dominika&wybraneDokad=ameryka-srodkowa:saint-lucia&wybraneDokad=afryka:reunion&wybraneDokad=azja:tajwan&wybraneDokad=ameryka-srodkowa:aruba&wybraneDokad=ameryka-poludniowa:peru&wybraneDokad=afryka:republika-poludniowej-afryki&wybraneDokad=azja:singapur&wybraneDokad=ameryka-srodkowa:martynika&wybraneDokad=ameryka-srodkowa:honduras&wybraneDokad=afryka:botswana&wybraneDokad=azja:kambodza&wybraneDokad=afryka:zimbabwe&wybraneDokad=bliski-wschod:armenia&wybraneDokad=afryka:tanzania&wybraneDokad=azja:chiny&wybraneDokad=afryka:gwinea-bissau&wybraneDokad=ameryka-srodkowa:gwadelupa&wybraneDokad=ameryka-srodkowa:st-maarten&wybraneDokad=ameryka-srodkowa:grenada&wybraneDokad=australia-i-oceania:nowa-zelandia&wybraneDokad=ameryka-srodkowa:curacao&wybraneDokad=ameryka-srodkowa:wielki-kajman&wybraneDokad=ameryka-poludniowa:chile&wybraneDokad=azja:arabia-saudyjska&wybraneDokad=australia-i-oceania:samoa&wybraneDokad=ameryka-poludniowa:brazylia&wybraneDokad=azja:kazachstan&wybraneDokad=ameryka-srodkowa:nikaragua&wybraneDokad=bliski-wschod:zjednoczone-emiraty-arabskie&wybraneDokad=ameryka-poludniowa:kolumbia&wybraneDokad=ameryka-srodkowa:trynidad-i-tobago&wybraneDokad=ameryka-srodkowa:puerto-rico&wybraneDokad=bliski-wschod:bahrajn&wybraneDokad=afryka:kenia&wybraneDokad=bliski-wschod:oman&wybraneDokad=azja:tajlandia&wybraneDokad=ameryka-srodkowa:st-kitts&wybraneDokad=azja:korea-poludniowa&wybraneDokad=ameryka-polnocna:kanada&wybraneDokad=ameryka-srodkowa:kostaryka&wybraneDokad=ameryka-poludniowa:boliwia&wybraneDokad=afryka:sierra-leone&wybraneDokad=azja:tadzykistan&wybraneDokad=azja:gruzja&wybraneDokad=ameryka-srodkowa:dominikana&wybraneDokad=bliski-wschod:jordania&wybraneDokad=europa:hiszpania:gran-canaria&wybraneDokad=azja:indonezja&wybraneDokad=azja:kirgistan&wybraneDokad=afryka:ghana&wybraneDokad=ameryka-srodkowa:salwador&wybraneDokad=ameryka-srodkowa:jamajka&wybraneDokad=azja:laos&wybraneDokad=afryka:wyspy-zielonego-przyladka&wybraneDokad=azja:bhutan&wybraneDokad=afryka:uganda&wybraneDokad=azja:japonia&wybraneDokad=australia-i-oceania:fidzi&wybraneDokad=azja:filipiny&wybraneDokad=ameryka-srodkowa:antigua&wybraneDokad=bliski-wschod:azerbejdzan&wybraneDokad=afryka:egipt&wybraneSkad=KTW&wybraneSkad=KRK&wybraneSkad=LUZ&wybraneSkad=LCJ&wybraneSkad=RZE&wybraneSkad=WMI&wybraneSkad=WAW&typTransportu=AIR&data=2026-12-27&data=2027-01-14&dataWylotu&dorosli=1996-01-01&dorosli=1996-01-01&dorosli=1996-01-01&dorosli=1996-01-01&dzieci=nie&liczbaPokoi=2&dowolnaLiczbaPokoi=nie&hotelUrl&produktUrl&sortowanie=cena-asc"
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
            wanted = Counter(parse_qsl(parts.query, keep_blank_values=True))
            actual = Counter(parse_qsl(current.query, keep_blank_values=True))
            preserved = current.netloc == parts.netloc and current.path.rstrip("/") == parts.path.rstrip("/") and all(actual[k] >= v for k,v in wanted.items())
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
    for target in [ITAKA_URL, "https://www.urlop.pl/all-inclusive/?filtr=typ:wypoczynek;transport:samolot;miasto:warszawa,warszawa-modlin,krakow,katowice,rzeszow,radom,lodz,lublin;od:27.12.2026;do:14.01.2027;dlugosc:14,18;bagaz-w-cenie:tak;transfer-w-cenie:tak;wyzywienie:all-inclusive;cena:1,16000", TUI_URL, BEST_REISEN_URL, WAKACJE_URL, ANEX_URL, RAINBOW_URL]:
        main(target)
