# unbold-scio: odstranit vyznačení správných odpovědí ze scio testů

Scio zveřejňuje cvičné testy pouze s vyznačenými odpověďmi. Script
`app/scio/strip_answers.py` umí v pdf verzi testu najít vyznačené odpovědi
a zvýraznění odstranit.

Jsou dvě cesty, jak ho použít:

- **Přes web** — nahrajete PDF na [pavel-koleckar.cz/scio](https://pavel-koleckar.cz/scio)
  a stáhnete si test bez odpovědí. Nic se nikam neukládá.
- **Z příkazové řádky** — popsáno níž. Chcete-li ho volat jako HTTP API nebo
  na něm něco stavět, popis služby je v [DOCUMENTATION.md](DOCUMENTATION.md).

---

## Požadavky

Abyste script spustili, musíte mít nainstalovaný python (vyvíjeno na 3.11)
a stažené tyto 2 balíčky:

```
pip install pikepdf PyMuPDF
```

---

## Základní použití: Odstranění zvýraznění odpovědí

Dva základní příkazy, spouštěné z kořene repozitáře:

**1. Nainstalovat balíčky** — stačí jednou

```
pip install pikepdf PyMuPDF
```

**2. Odstranit odpovědi**

```
python -m app.scio.strip_answers --src TEST.pdf --out TEST_bezOdpovedi.pdf --apply
```

---

## Další pokročilé možnosti, které je možné udělat - detailní přehled

Celý postup od nuly po hotový test bez odpovědí:

```
# 1. ověřte, že máte Python (vyvíjeno na 3.11)
python --version

# 2. nainstalujte balíčky - stačí jednou
pip install pikepdf PyMuPDF

# 3. přejděte do kořene tohoto repozitáře

# 4. BĚH NANEČISTO - nic nezapisuje, jen vypíše, co by odstranil (total nastavte na počet otázek v testu)
python -m app.scio.strip_answers --src TEST.pdf --total 60

# 5. OSTRÝ BĚH - když report sedí, spusťte:
python -m app.scio.strip_answers --src TEST.pdf --out TEST_bezOdpovedi.pdf --total 60 --apply

# 6. ověřte, že se v PDF nezměnilo nic jiného než odpovědi
python app/scio/verify_answers_cli.py TEST.pdf TEST_bezOdpovedi.pdf
```

Místo `TEST.pdf` dosaďte název svého testu a místo `60` počet otázek v něm.
Testované PDF musí ležet v kořeni repozitáře, nebo zadejte celou cestu.

---

## Použití detailněji

### 1. Běh nanečisto

```
python -m app.scio.strip_answers --src TEST.pdf --total 60
```

Nic nezapisuje. Vypíše každou nalezenou odpověď, aby se dalo zkontrolovat, že sctipt funguje správně:

Parametr `--total` je nepovinný. Bez něj běh sice vypíše, kolik úloh bylo
pokryto, ale neřekne, jestli nějaká nebyla přehlédnuta:

Zadávejte ho tedy vždy, když počet otázek znáte — je to jediná kontrola, která
odhalí odpověď, kterou skript nedetekoval.

### 2. Ostrý běh - odtučnění odpovědí

```
python -m app.scio.strip_answers --src TEST.pdf --out TEST_bezOdpovedi.pdf --total 60 --apply
```

| přepínač  | význam                                                                                                                               |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `--src`   | vstupní PDF (výchozí: `OSP_NSZ_2025_2026_T5_A.pdf`)                                                                                  |
| `--out`   | výstupní PDF (výchozí: `OSP_NSZ_2025_2026_T5_A_bezOdpovedi.pdf`)                                                                     |
| `--total` | počet otázek v testu. Nepovinné — pokud je zadán, musí být nalezena každá úloha od 1 do `--total`; pokud chybí, kontrola se přeskočí |
| `--apply` | **skutečně provést odtučnění**; bez něj skript pouze reportuje co by udělal a ukáže odpovědi                                         |

### 3. Ověření

Scriptem `verify_answers_cli.py` můžete automaticky ověřit, že se odstranění
odpovědí provedlo správně.

```
python app/scio/verify_answers_cli.py TEST.pdf TEST_bezOdpovedi.pdf
```

Pět nezávislých kontrol:

1. **Neporušenost textu** — každé slovo je stále na svém původním účaří. Slova
   se smějí _posunout_ na řádku, kde se odpověď zúžila; slovo, které zmizí,
   změní se nebo se přesune na jiný řádek, je chyba. Náhrady u doplňovacích úloh
   se rozpoznávají zvlášť (jedno `______` na jedno odstraněné slovo, na stejném
   účaří) a za rozdíl se nepovažují.
2. **Zbylé tučné písmo** — na žádném řádku s možností nezůstal tučný text.
3. **Zbylé rámečky** — nezůstal žádný rámeček odpovědi.
4. **Rozdíl vykreslených pixelů** — vykreslí obě PDF ve 2× zvětšení a vypíše,
   které oblasti se skutečně změnily, včetně nalezeného textu. Každá oblast by
   měla odpovídat odpovědi, kterou znáte z běhu nanečisto.
5. **Počet stran a obrázků** — beze změny.

---

## Podporované typy úloh

Skript rozpoznává tři způsoby, jimiž Scio vyznačuje správnou odpověď. Tyto se vyskytují v SCIO OSP a SCIO AJ, jiné jsem netestovat.

### 1. Tučný text odpovědi — `bold=`

Standardní případ výběru z možností. `(A)`–`(J)`

```
(A) přijatelná
(B) vysoká
(C) náležitá      <- tučně: toto je odpověď
(D) místná
```

Script pokrývá i speciální variantu zadání:

- **Dvě sady možností v jedné úloze.** Některé úlohy kladou ke společnému zadání
  dvě otázky a mají dvě sady možností, každou s vlastní odpovědí. Script je
  detekuje obě a obě odpovědi odtuční. Kde se sady dělí, se **nepozná podle
  písmen** — testy 2025/2026 mají `(A)`–`(D)` a `(E)`–`(H)`, synonymum /
  antonymum z roku 2019 má `(A)`–`(E)` a `(F)`–`(J)`. Script se proto řídí
  sazbou: druhá sada má vlastní nadpis (`antonymum`), takže od předchozí
  možnosti odskočí o víc než dvojnásobek běžné rozteče řádků.
- **Více uznaných odpovědí v jedné sadě.** Někdy komise dodatečně uzná dvě
  odpovědi a vyznačí obě — nadpis úlohy to pak říká přímo (`22. Na základě
  doporučení NOK uznány dvě správné odpovědi`). Script odtuční všechny
  vyznačené možnosti a v souhrnu je uvede jako `2 accepted answers`, ne jako
  konflikt. Podmínkou je, že aspoň jedna možnost v sadě zůstala netučná —
  tučnost se posuzuje porovnáním se sourozenci, takže sada, kde je tučné
  úplně všechno, neříká nic a přeskočí se.
- **Číslo úlohy sdílené s poznámkou.** Běžně stojí číslo v samostatném tučném
  úseku (`21. `), ale u takto okomentované úlohy je ve stejném úseku i text
  poznámky. Hlavičky se proto hledají podle začátku úseku (`EXHEAD`), ne podle
  celého. Kdyby se to minulo, spadnou možnosti pod předchozí úlohu a ta pak
  vypadá jako úloha s protichůdnými odpověďmi.
- **Číslo úlohy rozdělené do více úseků.** V některých testech (např. OSP
  květen 2019) je hlavička `1. ` uložená jako tři samostatné tučné úseky —
  `1`, `.` a mezera. Hlavička se proto skládá z tučných úseků na stejném řádku
  (`heading_at`), podobně jako písmeno možnosti `(C`+`)`. Úseky uvnitř textu
  možnosti se za hlavičku nepovažují, takže tučné „12. května“ v odpovědi
  úlohu nepřečísluje.
- **Starší testy (2018 a dříve).** Liší se jen technicky, struktura je stejná:
  - Písmo se jmenuje po windowsovsku (`Times New Roman,Bold` místo
    `TimesNewRomanPS-BoldMT`); obě jména jsou v tabulce `UNBOLD`.
  - Každý kousek textu je ve vlastním bloku `BT … ET` a velikost písma je
    v `Tf 9.96`, ne v matici. Oprava mezer proto počítá šířky včetně
    velikosti písma a hledá další ukotvení i za koncem bloku — jinak by se
    za zúženou odpovědí objevila mezera („diplomacie .“).
  - Vložená podmnožina obyčejného písma nemusí obsahovat písmeno, které je
    v tučné odpovědi (typicky velké `Ú`). Takové písmeno se přesune do
    nevloženého obyčejného písma stránky (`respell`), jinak by zmizelo.
  - Horní index („5 cm²“) je menší a výš než řádek, ale stále patří
    k možnosti, takže se odtuční i on.
- **Testy upravené v PDF editoru (OSP květen 2026).** Editor přidá vlastní
  podmnožiny písma (`/FXF1`, `/FXF2`) vedle původních (`/F5`, `/F9`), takže
  na stránce je tučný Times dvakrát. Odtučňuje se každý tučný zdroj, ne jen
  první se stejným jménem (`bold_map`). Editorova podmnožina čísluje glyfy
  jinak, proto se její text do obyčejného písma přepisuje podle Unicode
  (`respell`). Editor také dává každý kousek textu do vlastního `BT … ET`
  s `Td` hned za `BT`; takový `Td` je absolutní jako `Tm` a oprava mezer
  posouvá všechna taková ukotvení na řádku až k dalšímu úseku odpovědi.

### 2. Orámovaná odpověď — `frame=`

Používá se tam, kde je možností vzorec nebo graf.

```
┌──────────────────────────────────┐
│ (A)  d = 2 · (v/2)²              │   <- rámeček označuje odpověď
└──────────────────────────────────┘
```

### 3. Doplňování slovních tvarů

Žádné možnosti. Odpovědí je tučné slovo stojící tam, kam patří vynechávka,
uvozené velkými písmeny v závorce:

> After days of worrying about the exam results, she felt immense **relief**
> when she saw she had passed with flying colours. (RELIEVE)

Slovo se nahradí podtržítky:

> After days of worrying about the exam results, she felt immense `______`
> when she saw she had passed with flying colours. (RELIEVE)

---

## Jak vypadá výsledek

Ukázkové testy:

```
OSP_NSZ_2025_2026_T5_A.pdf   20 stran, 66 otázek   bold=66 frame=4 gap=0
AJ_březen2026.pdf            12 stran, 60 otázek   bold=52 frame=0 gap=8
OSP březen I 2019 A.pdf      18 stran, 66 otázek   bold=67 frame=2 gap=0
```

---

## Přidání nového typu úlohy

Záchranná síť je kontrola pokrytí. Pokud nový test hlásí
`missing: [53, 54, ...]`, nesou tyto úlohy vyznačení, které skript zatím nezná.
Užitečné vstupní body:

| co měníte                                | kde                            |
| ---------------------------------------- | ------------------------------ |
| která označení se počítají jako možnosti | `LABEL`                        |
| kde se úloha dělí na dvě sady možností   | `option_sets()`                |
| jak se pozná hlavička úlohy              | `heading_at`, `EXHEAD` / `EXNUM` |
| jak je ohraničen text možnosti           | `options()`                    |
| který tučný řez se na co odtučňuje       | `UNBOLD` / `bold_map()`        |
| co se považuje za rámeček odpovědi       | `frames()` / `answer_frames()` |
| nápověda a vynechávka u doplňování       | `CUE`, `GAP`, `gap_bytes()`    |
| řízení jedné stránky                     | `process_page()`               |

Dvě věci, které je dobré vědět před úpravami:

- **Názvy fontových zdrojů nejsou napříč stránkami stabilní.** Tentýž řez je na
  jedné stránce `/TT8` a na jiné `/C2_3` — jen v testu OSP je 13 různých
  rozložení. Řezy se proto dohledávají pro každou stránku zvlášť podle BaseFont
  _a_ Subtype, takže WinAnsi se mapuje na WinAnsi a Identity-H na Identity-H.
  Tučná a běžná podmnožina písma mají na všech kontrolovaných stránkách shodné
  CID, takže výměna fontu nikdy nevyžaduje překódování bajtů.
- **Nejtěžší je oprava mezer.** Posuny `TD`/`Td` jsou počítány od počátku
  k počátku a nezávisejí na vykreslené šířce glyfů, takže zúžení úseku otevře
  mezeru, pokud ji nepohltí _následující_ polohovací operátor. Vyskytují se tři
  idiomy: relativní `Td` na stejném řádku (pohltí ji), `Tm` uprostřed řádku,
  který znovu absolutně ukotví x (je nutné ho posunout, jinak text skočí zpět na
  pozici odpovídající tučnému písmu), a `Td` na konci řádku (vrátí nasčítaný
  posun, aby další řádky zůstaly na místě). Některé úseky nemají polohovací
  operátor vůbec a navazují na pero, takže ten následující může dlužit změny
  hned několika úseků. Po posledním úseku odpovědi se už nepohlcuje nic — právě
  díky tomu se text mimo odpovědi nehne.

- **Zalomení řádku se nemusí hledat hned za úsekem.** `options()` zahazuje
  úseky, které obsahují jen mezeru — a mezera na konci řádku je přesně takový
  úsek, takže `Td` s jejím zalomením leží až za ním. Když se posun nevrátí
  právě tam, odskočí celý další řádek odpovědi (`legislativně` / `upraveny.`
  na straně 6 testu z roku 2019).

- **Účaří se počítá z textové matice, ne z vykresleného textu.** Kromě
  `Tm`/`Td`/`TD` ho posouvá i `T*` (a `'` / `"`), který se řídí proklikem z `TL`
  nebo z posledního `TD`. Když se `T*` přehlédne, čtou se od první jeho výskytu
  všechna účaří o řádek výš, ukotvení `Tm` uprostřed řádku pak vypadá jako nový
  řádek a oprava mezer ho nechá být — v odpovědi zůstane díra před znakem, který
  se sází z jiného fontu (`ě`, `č`, `ů`).

---

## Omezení

- Odpovědi se poznávají podle toho, jak jsou _vyznačené_, ne čtením testu.
  Dokument bez tučného písma, bez rámečku a bez tučného doplňovaného slova
  skript neřeší.
- Získaný klíč správných odpovědí se nikam neukládá. Vezměte si ho z reportu
  běhu nanečisto ještě před zápisem — ve výstupu už není.
- `--total` nemá definovanou výchozí hodnotu a při vynechání se kontrola přeskočí,
  takže běh bez něj nedokáže ohlásit přehlédnutou odpověď. Pro každý test ho musíte nastavit ručně podle počtu otázek.
