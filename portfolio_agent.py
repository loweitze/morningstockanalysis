"""
Daglig aktie-/porteføljeanalyse.
Henter kurser, lader Claude søge nyheder og lave en buy/hold/sell-vurdering,
og poster resultatet til Discord. Køres af GitHub Actions hver morgen.
"""

import os
import datetime
import requests
import yfinance as yf
from anthropic import Anthropic

# --- Konfiguration -----------------------------------------------------------

# Din portefølje: ticker -> antal aktier.
# Danske aktier har .CO (København), fx NOVO-B.CO. Amerikanske bare symbolet.
PORTFOLIO = {
    "NOVO-B.CO": 50,
    "MAERSK-B.CO": 2,
    "AAPL": 10,
    "MSFT": 5,
}

MODEL = "claude-sonnet-4-6"   # kan skiftes til claude-opus-4-8 for dybere analyse

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
DISCORD_WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]

client = Anthropic(api_key=ANTHROPIC_API_KEY)


# --- Datahentning ------------------------------------------------------------

def hent_portefolje_data():
    """Henter seneste kurs og dagsændring for hver aktie."""
    raekker = []
    for ticker, antal in PORTFOLIO.items():
        hist = yf.Ticker(ticker).history(period="5d")
        if hist.empty:
            print(f"Advarsel: ingen data for {ticker}")
            continue
        seneste = float(hist["Close"].iloc[-1])
        forrige = float(hist["Close"].iloc[-2]) if len(hist) > 1 else seneste
        dag_pct = (seneste - forrige) / forrige * 100 if forrige else 0
        raekker.append({
            "ticker": ticker,
            "antal": antal,
            "pris": round(seneste, 2),
            "dag_pct": round(dag_pct, 2),
            "vaerdi": round(seneste * antal, 2),
        })
    return raekker


# --- Analyse via Claude ------------------------------------------------------

def lav_analyse(portefolje):
    samlet = sum(r["vaerdi"] for r in portefolje)
    oversigt = "\n".join(
        f"- {r['ticker']}: {r['antal']} stk, kurs {r['pris']} "
        f"({r['dag_pct']:+.2f}% i dag), værdi {r['vaerdi']:.0f}"
        for r in portefolje
    )

    prompt = f"""Du er min personlige aktie-research-assistent. Her er min portefølje pr. {datetime.date.today():%d-%m-%Y}:

{oversigt}

Samlet værdi: {samlet:.0f}

Søg efter de seneste nyheder (sidste 24-48 timer) om disse selskaber og det \
generelle marked. Giv mig derefter:

1. Kort markedsoverblik (2-3 sætninger)
2. De vigtigste nyheder pr. aktie, der har reel betydning
3. En buy/hold/sell-vurdering pr. aktie med kort begrundelse

Hold det kort og konkret. Svar på dansk. Dette er research til mig selv."""

    resp = client.messages.create(
        model=MODEL,
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
        tools=[{"type": "web_search_20250305", "name": "web_search"}],
    )
    tekst = "\n".join(b.text for b in resp.content if b.type == "text")
    return tekst, samlet


# --- Levering til Discord ----------------------------------------------------

def send_til_discord(tekst):
    """Discord tillader max 2000 tegn pr. besked, så vi deler op på linjer."""
    graense = 1900
    blokke, aktuel = [], ""
    for linje in tekst.split("\n"):
        if len(aktuel) + len(linje) + 1 > graense:
            blokke.append(aktuel)
            aktuel = linje
        else:
            aktuel = f"{aktuel}\n{linje}" if aktuel else linje
    if aktuel:
        blokke.append(aktuel)

    for blok in blokke:
        r = requests.post(DISCORD_WEBHOOK_URL, json={"content": blok})
        r.raise_for_status()


# --- Kør ---------------------------------------------------------------------

def main():
    portefolje = hent_portefolje_data()
    if not portefolje:
        send_til_discord("⚠️ Kunne ikke hente kursdata i dag.")
        return

    analyse, samlet = lav_analyse(portefolje)
    dato = datetime.date.today().strftime("%d-%m-%Y")
    header = f"📊 **Morgenanalyse {dato}** — samlet værdi: {samlet:.0f} kr.\n\n"
    send_til_discord(header + analyse)


if __name__ == "__main__":
    main()
