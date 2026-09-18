# personal-tools-api

FastAPI služba, která vystavuje osobní nástroje jako HTTP API. Běží na
[Fly.io](https://fly.io), volá se z Astro webu hostovaného na Netlify.

Zatím obsahuje jeden nástroj: **odstraňovač vyznačených odpovědí ze scio testů**
(skripty v `app/scio/`, zabalené jako endpoint).

Tenhle soubor popisuje **službu**. Návod pro uživatele nástroje — co skript
umí, jaké typy úloh pozná a jak ho spustit z příkazové řádky — je
v [README.md](README.md).

---

## Co je potřeba udělat, aby plán fungoval

Stručný přehled; detaily v sekcích níž.

| # | Krok | Kde | Stav |
| - | ---- | --- | ---- |
| 1 | Naklonovat / commitnout tento repozitář | lokálně | ✅ `github.com/Meowwy/tools` |
| 2 | `fly launch --no-deploy` a zvolit jméno aplikace | terminál | ✅ `personal-tools-api`, region `ams` |
| 3 | `CORS_ORIGINS` — pro `pavel-koleckar.cz` už nastaveno | `fly.toml` | ✅ `fly launch` to přepsal, vráceno zpět |
| 4 | `fly deploy` | terminál | ✅ |
| 5 | Ověřit `https://<app>.fly.dev/health` a `/docs` | prohlížeč | ✅ |
| 6 | Na Astro webu udělat stránku s formulářem | Netlify | ✅ `/scio`, adresa API je v `src/config.ts` |

Hotové je všechno ostatní: skripty jsou zabalené, API běží, testy procházejí,
Docker image a `fly.toml` jsou připravené.

---

## Jak to funguje

```
Astro web (Netlify)  ──POST multipart/form-data──►  personal-tools-api (Fly.io)
   uživatel nahraje PDF                               strip_answers.py
   ◄── JSON: report + PDF v base64 ────────────────    (+ verify_answers.py)
```

PDF se nikam neukládá — zpracuje se v paměti a odešle zpátky. Nic si
neuchováváme, žádná databáze.

⚠️ **Report je zároveň klíč správných odpovědí.** Skript nikam neukládá, která
možnost byla správně — jakmile se PDF přepíše, je ta informace pryč. Proto
endpoint vrací report *spolu* s PDF v jedné odpovědi. Pokud chcete klíč,
uložte si ho z reportu.

---

## API

Interaktivní dokumentace je na `/docs` (Swagger) a `/redoc`.

### `POST /api/scio/analyze` — běh nanečisto

Odpovídá `python strip_answers.py --src TEST.pdf --total 60`. Nic nemění,
jen vypíše, co našel.

| pole | typ | povinné | význam |
| ---- | --- | ------- | ------ |
| `file` | soubor | ano | PDF scio testu s vyznačenými odpověďmi |
| `total` | int | ne | počet otázek v testu — kontrola, že nic nechybí |

```jsonc
{
  "report": {
    "pages": 20,
    "bold": 66, "frame": 4, "gap": 0,
    "total_found": 70,
    "exercises_covered": 66,
    "expected_total": 66,
    "missing": [],          // čísla úloh, u kterých se odpověď nenašla
    "conflicts": [],        // úlohy s nejednoznačným vyznačením
    "marks": [
      { "page": 2, "kind": "bold", "exercise": "1",
        "label": "(B)", "text": "jasné – čilejší" }
    ],
    "log": ["page  2: bold=4 frame=0 gap=0", "    bold  ex   1  (B) 'jasné – čilejší'"]
  }
}
```

`kind` je `bold` (tučná odpověď), `frame` (orámovaná) nebo `gap` (doplňování
slovního tvaru).

### `POST /api/scio/strip` — ostrý běh

Odpovídá `strip_answers.py --apply`.

| pole | typ | výchozí | význam |
| ---- | --- | ------- | ------ |
| `file` | soubor | — | PDF scio testu |
| `total` | int | — | počet otázek (kontrola pokrytí) |
| `format` | `json` \| `pdf` | `json` | jak vrátit výsledek |
| `verify` | bool | `false` | spustit i `verify_answers.py` (jen u `format=json`) |

`format=json` (doporučeno — v jednom kole dostanete klíč i soubor):

```jsonc
{
  "report": { /* jako u /analyze */ },
  "filename": "OSP_NSZ_2025_2026_T5_A_bezOdpovedi.pdf",
  "pdf_base64": "JVBERi0xLjQK…",
  "verify": ["=== 1. text integrity …", "  pages with differing text: 0", "…"]
}
```

`format=pdf` vrátí rovnou soubor (`Content-Disposition: attachment`), report se
zahodí.

`verify=true` spustí všech pět kontrol popsaných v [README.md](README.md). Je to **pomalé** —
vykresluje každou stránku ve 2× zvětšení, u dvacetistránkového testu to trvá
jednotky sekund. Pro běžné použití nechte vypnuté.

### Chybové stavy

| kód | kdy |
| --- | --- |
| 400 | prázdný soubor, nečitelné nebo zaheslované PDF |
| 413 | soubor > `MAX_UPLOAD_BYTES`, nebo víc stran než `MAX_PAGES` |
| 415 | nahraný soubor není PDF |
| 422 | nenašla se ani jedna vyznačená odpověď |

Text chyby je v `detail` a je česky — dá se zobrazit uživateli přímo.

### `GET /health`

`{"status": "ok"}`. Používá to health check na Fly.

---

## Lokální vývoj

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Otevřete <http://127.0.0.1:8000/docs> a zkuste endpoint přímo z prohlížeče.

### Testy

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Testy, které potřebují skutečný scio test, se přeskočí, dokud jim ho
neukážete (PDF jsou Scia, v repu nejsou):

```powershell
$env:SCIO_TEST_PDF = "C:\cesta\k\OSP_NSZ_2025_2026_T5_A.pdf"
.\.venv\Scripts\python.exe -m pytest tests -q
```

Ověřeno proti referenčním testům:

```
OSP_NSZ_2025_2026_T5_A.pdf   20 stran   bold=66 frame=4 gap=0   66/66 úloh
OSP_NSZ_2025_2026_T5_B.pdf   20 stran   bold=65 frame=4 gap=0   66/66 úloh
AJ_březen2026.pdf            12 stran   bold=52 frame=0 gap=8   60/60 úloh
OSP březen I 2019 A.pdf      18 stran   bold=67 frame=2 gap=0   66/66 úloh
```

a u všech projde všech pět kontrol ve `verify` čistě.

---

## Nasazení na Fly.io

Lokálně neběží Docker daemon, ale nevadí — Fly image sestaví na svém vzdáleném
builderu.

```powershell
# 1. vytvořit aplikaci (jméno si zvolte; NEspouštět deploy hned)
fly launch --no-deploy

# 2. nasadit
fly deploy

# 3. ověřit
fly status
fly logs
curl https://<jmeno-aplikace>.fly.dev/health
```

`fly launch` přepíše `app` a případně `primary_region` ve `fly.toml`. Ostatní
nastavení (env, health check, autostop) nechte být.

### Než nasadíte: nastavte CORS

Tohle je jediná věc, která rozbije volání z webu, i když API jinak funguje.
Prohlížeč požadavek z Netlify webu zablokuje, dokud tam vaše doména není.
Pro portfolio na `pavel-koleckar.cz` je ve `fly.toml` nastaveno:

```toml
[env]
  CORS_ORIGINS = "https://pavel-koleckar.cz,https://www.pavel-koleckar.cz,http://localhost:4321"
  CORS_ORIGIN_REGEX = '^https://([\w-]+--)?pavel-koleckar-portfolio\.netlify\.app$'
```

Pravidla, na kterých se to nejčastěji zasekne:

- **Origin je jen schéma + doména (+ port).** Žádné lomítko na konci, žádná
  cesta. `https://pavel-koleckar.cz/` nebo `https://pavel-koleckar.cz/nastroje`
  jsou špatně.
- **`http://` a `https://` jsou různé originy.** V produkci stačí `https://`,
  Netlify stejně přesměrovává.
- **`www.` je taky jiný origin**, proto je v seznamu zvlášť. Netlify jednu
  variantu přesměrovává na druhou podle toho, kterou máte jako primární doménu,
  takže rozhoduje ta, ze které se stránka nakonec načte — mít tam obě je
  nejjednodušší.
- **`pavel-koleckar-portfolio.netlify.app` v seznamu být nemusí** — pokryje ho
  regex, stejně jako deploy previews
  (`deploy-preview-12--pavel-koleckar-portfolio.netlify.app`) a branch deploys.
  Regex je schválně omezený na tenhle jeden web; `^https://.*\.netlify\.app$`
  by dovolil volat API komukoliv, kdo si na Netlify něco nasadí.
- `http://localhost:4321` je výchozí port `astro dev`. Když si ho změníte,
  upravte i tady.

Ověřeno testy (`test_portfolio_origins_pass_preflight` a
`test_other_origins_are_refused`), takže se to nerozbije potichu.

Změna env proměnné vyžaduje `fly deploy` (ne restart).

### Konfigurace

| proměnná | výchozí | význam |
| -------- | ------- | ------ |
| `CORS_ORIGINS` | `http://localhost:4321` | čárkou oddělené domény, které smí API volat z prohlížeče |
| `CORS_ORIGIN_REGEX` | (prázdné) | regex pro další povolené domény, typicky Netlify previews |
| `MAX_UPLOAD_BYTES` | `26214400` (25 MB) | limit velikosti nahraného PDF |
| `MAX_PAGES` | `80` | limit počtu stran |
| `VERIFY_TIMEOUT_S` | `120` | timeout pro `verify=true` |

### Náklady a chování stroje

`fly.toml` je nastavený na `auto_stop_machines = "stop"` a
`min_machines_running = 0`, takže se stroj mezi použitími vypne. První požadavek
po delší pauze zaplatí ~1–2 s studený start. Pro osobní nástroj se to vejde do
Fly free tieru. Když chcete mít API vždy nahřáté, dejte
`min_machines_running = 1` (pak se ale platí nepřetržitě).

---

## Napojení na Astro web (Netlify)

### 1. Adresa API

Adresa API není tajná a web je statický, takže je natvrdo v `src/config.ts`
portfolia — na Netlify se tím pádem nemusí nic nastavovat:

```ts
export const API_URL =
  import.meta.env.PUBLIC_API_URL ?? 'https://personal-tools-api.fly.dev';
```

Když si pustíte API lokálně, přebijte to v `.env` Astro projektu. Prefix
`PUBLIC_` je nutný, aby se proměnná dostala do kódu běžícího v prohlížeči:

```
PUBLIC_API_URL=http://127.0.0.1:8000
```

### 2. Komponenta, která nahraje PDF a nabídne stažení

Klientský skript na Astro stránce:

```js
const API = import.meta.env.PUBLIC_API_URL;

async function stripAnswers(file, total) {
  const fd = new FormData();
  fd.append("file", file);
  if (total) fd.append("total", String(total));

  const res = await fetch(`${API}/api/scio/strip`, { method: "POST", body: fd });
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail);            // hlášky z API jsou česky
  }

  const { report, filename, pdf_base64 } = await res.json();

  // base64 -> Blob -> stažení
  const bytes = Uint8Array.from(atob(pdf_base64), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);

  return report;   // obsahuje i klíč správných odpovědí — zobrazte ho uživateli
}
```

Dobré UI ukáže z reportu aspoň:

- kolik odpovědí se našlo (`total_found`) a kolik úloh pokrylo
  (`exercises_covered` / `expected_total`),
- varování, když `missing` není prázdné — **to je jediná kontrola, která odhalí
  přehlédnutou odpověď**, a proto se vyplatí nechat uživatele zadat počet otázek,
- klíč správných odpovědí z `marks` (`exercise` → `label`), protože po stažení
  už ho nikde jinde nezíská.

### 3. Volat přímo z prohlížeče, ne přes Netlify funkci

Netlify Functions mají limit 6 MB na request a 10 s na běh; scio testy jsou
1–2 MB a zpracování trvá pod sekundu, takže by to většinou prošlo, ale nemá to
smysl — jen by se PDF přenášelo dvakrát. Volejte Fly přímo z prohlížeče a
spolehněte se na CORS.

---

## Struktura repozitáře

```
app/
  main.py              FastAPI app, CORS, /health
  config.py            nastavení z env proměnných
  routers/scio.py      validace uploadu a tvary odpovědí
  services/scio.py     řídí skripty nad byty místo souborů
  scio/                samotný stripper, spustitelný i z příkazové řádky
tests/test_scio.py
Dockerfile
fly.toml
```

### Vrstvy

`app/scio/strip_answers.py` a `app/scio/verify_answers_cli.py` jsou samotný
nástroj. Původně žily v samostatném projektu fix-scio; ten je zrušený a tohle
je teď jejich jediné místo. Pořád se dají spustit samostatně:

```powershell
.\.venv\Scripts\python.exe -m app.scio.strip_answers --src TEST.pdf --total 66 --apply
.\.venv\Scripts\python.exe app/scio/verify_answers_cli.py TEST.pdf TEST_bezOdpovedi.pdf
```

Nechte to tak. Tyhle dva soubory umí PDF a nevědí nic o HTTP; všechno, co je
ohýbá do API (práce s byty místo souborů, report jako data), patří do
`app/services/scio.py`. Jediný ústupek tomu, že se `strip_answers.py` i
importuje, je schování `sys.stdout` za `if __name__ == "__main__"` — dlouho
běžícímu serveru nejde přepsat stdout.

### Přidání dalšího nástroje

Nový router v `app/routers/`, nový modul v `app/services/`, zaregistrovat
v `app/main.py`. CORS, limity i health check jsou už globální.

---

## Omezení

Dědí se z původních skriptů:

- Odpovědi se poznávají podle **vyznačení**, ne čtením testu. PDF bez tučného
  písma, bez rámečků a bez tučného doplňovaného slova skript nevyřeší.
- Rozpoznané jsou tři způsoby vyznačení (tučně / rámeček / doplňování slovního
  tvaru), testované na SCIO OSP a SCIO AJ. Jiný formát skončí buď na 422, nebo
  na neprázdném `missing`.
- Bez `total` se kontrola pokrytí přeskočí a API nedokáže ohlásit přehlédnutou
  odpověď.
