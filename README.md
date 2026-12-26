# 🚀 Termiiiinal

**Sam terminal — bez UI GTK — z klikalnym drzewem, stale aktywnym shellem, komendą `motywy` i kreatorem konfiguracji przy pierwszym uruchomieniu.**

Wewnątrz bufora terminala są dwa panele:
- **góra** — pełnoszerokościowe, super fancy **drzewo katalogów** (ANSI truecolor): klikalne myszką i w pełni sterowane klawiaturą,
- **dół** — **stale działający shell** (prawdziwy PTY), widoczny od startu razem z promptem.

Do tego: **konfiguracja pierwszego uruchomienia** (motyw, czcionka, układ, powłoka) zapisywana w `~/.config/termiiiinal/config.json`, komenda **`motywy`** (klikalny wybór z podglądem na żywo + tryb tekstowy), **automatyczne aktualizowanie całego widoku przy zmianie czcionki** (siatka, PTY, drzewo, shell, kreator, motywy) oraz **przerobiony OpenCode** — z motywami Termiiiinala i paskiem statusu z danymi normalnego shella (`user@host`, katalog, powłoka, gałąź git, model).

![Termiiiinal](docs/screenshot.png)

Pasek tytułu na zrzucie pochodzi od menedżera okien. Zrzut to sam bufor terminala: u góry drzewo (z zaznaczonym pierwszym wierszem), u dołu prompt shella. W nagłówku drzewa, zaraz obok `TERMIIIINAL`, widać dane z normalnego shella: `gabeczkag@laptop · fish`; obok data, godzina i pora dnia.

## 🛠️ Konfiguracja przy pierwszym uruchomieniu

Gdy brakuje `~/.config/termiiiinal/config.json` (lub ma `"configured": false`), przy starcie otwiera się **kreator w terminalu** — jeszcze przed uruchomieniem shella i drzewa:

- **Motyw** — `‹ Neon ›` (5 motywów) z **podglądem na żywo** całego ekranu,
- **Czcionka** — `‹ 13 pt ›` (10–20 pt); zmiana **od razu** przelicza metryki, kolumny/wiersze, rozmiar PTY i przerysowuje kreator w nowej siatce,
- **Układ** — `Drzewo + shell` albo `Tylko terminal`,
- **Powłoka** — fish / bash / zsh / sh (wykryte w systemie),
- **Zapisz i uruchom** / **Domyślne i uruchom**.

Obsługa: `↑↓`/`Tab` wybór, `←→`/`Enter` zmiana, `Enter` na przycisku zapisuje, `Esc` = anuluj (przy pierwszym uruchomieniu: zapisz domyślne i uruchom), `Ctrl+Shift++/-/0` = zmiana czcionki na żywo, mysz: klik w `‹ ›` lub przyciski. Po zapisie terminal od razu startuje z wybranymi ustawieniami (nowa powłoka, układ, motyw, czcionka).

Później kreator otworzysz:
- komendą **`konfiguracja`** w terminalu (działa też na uruchomionym oknie — zmiana motywu/czcionki/układu/powłoki jest stosowana od razu, a nowa powłoka restartuje shell),
- albo `termiiiinal --configure` przy starcie (nawet gdy konfiguracja już istnieje).

Plik konfiguracji (`~/.config/termiiiinal/config.json`, respektuje `XDG_CONFIG_HOME`):

```json
{
  "configured": true,
  "theme": "neon",
  "font_size": 13.0,
  "layout": "split",
  "shell": "/bin/fish",
  "font": null
}
```

Kolejność ustawień: jawne opcje CLI / zmienne środowiskowe (`TERMIIIINAL_THEME`, `TERMIIIINAL_FONT_SIZE`) → plik konfiguracji → wartości domyślne. Zmiana motywu (`Ctrl+Shift+T`, `motywy`, kreator) i rozmiaru czcionki (`Ctrl+Shift++/-/0`) zapisuje się automatycznie; układ i powłoka zapisują się w kreatorze.

## 🎨 Komenda `motywy`

Wewnątrz Termiiiinala:

```bash
motywy                 # otwiera klikalny wybór motywu z podglądem na żywo (↑↓, Enter, Esc, mysz)
motywy matrix          # ustawia motyw Matrix od razu (OSC 7790) i zapisuje w configu
motywy 4               # 4. motyw (Ocean)
motywy next            # następny motyw
motywy prev            # poprzedni motyw
motywy --lista         # wypisuje listę motywów (bez otwierania wyboru)
```

- Samo `motywy` wysyła prywatne OSC 7791 → aplikacja pokazuje ekran wyboru (wszystkie 5 motywów z próbkami kolorów i podglądem; wybranie strzałkami zmienia motyw całego okna na żywo, `Enter`/`Zastosuj` zapisuje, `Esc`/`Anuluj` przywraca poprzedni).
- `motywy <nazwa|numer|next|prev>` wysyła OSC 7790 → motyw zmienia się natychmiast, drzewo przerysowuje się w nowej palecie, a wybór trafia do konfiguracji.
- Poza Termiiiinalem (albo z `--lista`) komenda wypisuje kolorową listę motywów i nie zmienia okna; wtedy użyj `termiiiinal --theme nazwa`.
- Po instalacji poza aplikacją dostępne jest też `termiiiinal-motyw`.

## ⚡ Automatyczna aktualizacja „ze wszystkim”

- **Czcionka** (`Ctrl+Shift++`, `Ctrl+Shift+-`, `Ctrl+Shift+0`, strzałki w kreatorze albo `--font-size`): natychmiast przeliczane są metryki Pango, liczba kolumn/wierszy, rozmiar PTY (`TIOCSWINSZ` + `SIGWINCH`), podział drzewo/shell, głębokość drzewa, ekran kreatora lub wyboru motywu oraz kursor. Skrót klawiszowy zapisuje nowy rozmiar w configu; podgląd w kreatorze zapisuje się dopiero przy „Zapisz” (anulowanie przywraca poprzedni rozmiar).
- **Motyw**: podgląd na żywo w kreatorze i wyborze motywu; zapis przy zatwierdzeniu; paleta terminala, drzewa, nagłówków, hoverów i podglądów zmienia się natychmiast.
- **Układ**: zmiana `Drzewo + shell` ↔ `Tylko terminal` w kreatorze jest stosowana od razu po zapisie (włącza/wyłącza panel drzewa nad działającym shellem bez restartu okna).
- **Powłoka**: zmiana w kreatorze na działającym oknie kończy starą sesję i od razu startuje nową powłokę w bieżącym katalogu drzewa; w pierwszym uruchomieniu wybrana powłoka startuje od razu.
- **Rozmiar okna / pełny ekran**: przelicza podział, przerysowuje drzewo i odświeża prompt.
- **Pliki w katalogu**: drzewo pokazuje aktualny stan przy każdej nawigacji/odświeżeniu; komenda `tree` w shellu odświeża panel drzewa (OSC 7788) bez zabierania promptu.

## 🖥️ Układ: drzewo u góry + shell na dole

- Shell startuje **od razu** i zajmuje dolny panel (`max(4, min(10, rows // 5))` wierszy). Jego wyjście przewija się tylko w dolnym panelu (obszar przewijania terminala), a drzewo u góry zostaje na miejscu.
- Jeśli shell (np. fish z `fastfetch`) wypisze greeter, Termiiiinal po uspokojeniu się shella czyści **tylko dolny panel** i odświeża prompt — tylko gdy nic jeszcze nie wpisałeś.
- Górny panel drzewa dostaje resztę wysokości; głębokość dobiera się automatycznie (3 → 2 → 1 → 0), żeby zmieścić się bez przewijania. Gdy zostaje wolny wiersz, na dole drzewa rysuje się gradientowy separator.
- Nagłówek (ramka z gradientem, `TERMIIIINAL`, polska data, godzina, pora dnia) rozciąga się na **całą szerokość terminala**.
- `--no-tree` uruchamia zwykły terminal pełnoekranowy; komenda `tree` w takim shellu i tak włączy panel drzewa nad shellem.

## 🌳 Drzewo: mysz i pełna klawiatura

Fokus startuje na drzewie (wybrany wiersz ma podświetlenie; kursor shella jest wtedy ukryty). Fokus przełącza się między drzewem a shellem przez `Tab`, `F6`, `Esc`, kliknięcie panelu shella albo… po prostu zaczęcie pisać — pierwsza litera automatycznie przełącza do shella i wpisuje się do promptu.

### W fokusie drzewa
| Wejście | Działanie |
|---|---|
| `↑` / `↓` | wybór poprzedniego / następnego wiersza |
| `Home` / `End` | pierwszy / ostatni wiersz |
| `PageUp` / `PageDown` | skok o pół panelu |
| `Enter` | wejście do wybranego folderu albo otwarcie pliku (w pustym folderze: fokus na shell) |
| `→` | wejście do wybranego folderu |
| `←` / `Backspace` | powrót do folderu wyżej (stary folder zostaje zaznaczony) |
| `Tab` / `F6` / `Esc` | przełączenie fokusu do shella |
| litera / spacja / znak | automatyczne przełączenie do shella i wpisanie znaku |
| `Ctrl+Shift+T` / `N` / `W` / `F` / `+` `-` `0`, `F11` | motyw / nowe okno / zamknij / pełny ekran / czcionka (zapisuje się) |

### W fokusie shella
- Wszystkie klawisze idą do PTY jak w normalnym terminalu (strzałki = historia, `Tab` = dopełnianie, `Ctrl+C`, `Ctrl+R`, programy pełnoekranowe…).
- `F6` (gdy drzewo jest widoczne i nie działa aplikacja na ekranie alternatywnym) przełącza z powrotem do drzewa.
- Po zmianie katalogu w drzewie pierwsze przejście/wpisananie znaku w shellu wykonuje `cd -- <katalog drzewa>` (działa też dla ścieżek ze spacjami, polskimi znakami i apostrofami — także w fishu).

### Mysz
- **Klik w folder** → wejście do folderu; **klik w plik** → otwarcie w domyślnym programie (GIO / `xdg-open`).
- **Klik w breadcrumb** (`Dom › katalog › podkatalog`) lub `↑ W górę` → przejście do przodka / folderu wyżej.
- **Hover** nad klikalnym obszarem: delikatna ramka i kursor „łapka”.
- **Klik w dolny panel** → fokus na shell (zaznaczanie tekstu, kółko myszy, środkowy przycisk = wklej, raportowanie myszy do aplikacji).
- Podczas działania aplikacji na ekranie alternatywnym (`vim`, `less`, `htop`…) panel drzewa jest ukryty, a klawisze i mysz należą do aplikacji; po wyjściu drzewo wraca.

### Komenda `tree`
```bash
tree                 # klikalne drzewo nad shellem (w Termiiiinalu, OSC 7788)
tree -L 2 ~/projekty # limit głębokości
tree --all           # pokaż ukryte pliki i ciężkie katalogi
tree --static        # wypisz statyczne drzewo (także w Termiiiinalu)
tree --watch         # statyczne odświeżanie na żywo (Ctrl+C kończy)
termiiiinal-tree     # to samo co tree, także poza Termiiiinalem (statycznie)
```

Opcje `tree`: `-a/--all`, `-L/--depth N`, `--static`/`--no-tui`, `--watch`, `--no-icons`, `--no-size`, `--no-date`, `--no-git`, `--no-hint`, `--no-color`, `--color {auto,always,never}`, `--theme`, `--version`.

### Co czyni drzewo „super fancy”
- **Pasek nagłówka z danymi normalnego shella**: `user@host` (np. `gabeczkag@laptop`), nazwa powłoki (`fish`/`bash`/…), ścieżka katalogu, gałąź git, a do tego polska data, godzina i pora dnia. W wąskim oknie ozdobny dopisek „drzewo katalogów” znika pierwszy — dane shella zostają. `tree` poza aplikacją też pokazuje te dane (z bieżącego środowiska).
- **Pełnoszerokościowa ramka truecolor** (`╭─ … ─╮`) z gradientowym `TERMIIIINAL`, ikonami, polską datą, godziną i porą dnia.
- **Klikalny breadcrumb** (` Dom › betterterminalk › termiiiinal`) po lewej i `↑ W górę` po prawej.
- **121 ikon Nerd Font / Font Awesome** (`termiiiinal/nerd_icons.py`) dopasowanych do każdego wpisu (języki, narzędzia, dokumenty, obrazy, archiwa, foldery specjalne…), fallback `file`.
- **Gradientowe gałęzie** (`├──`, `╰──`, `│`) zmieniające kolor z głębokością; **prawa kolumna**: rozmiary, liczba elementów, `*` dla wykonywalnych, `→ cel` dla dowiązań.
- **Git**: gałąź i liczba zmian w linii katalogu (`main · 2 zmiany` / `czysto`) oraz znaczniki `M/A/D/R/C/U/??`.
- **Stopka**: podsumowanie (`N katalogów · M plików · łącznie X · ukryto N (--all)`) i podpowiedź klawiatury (`Shell aktywny poniżej · ↑↓ wybór · Enter wejdź/otwórz · ←/Backspace w górę · wpisz = shell · F6 przełącz`).
- Domyślnie ukrywa `.dotfiles` i ciężkie katalogi (`node_modules`, `__pycache__`, `.git`, `.venv`, `target`, `dist`, `build`…); `--all` pokazuje wszystko. Limity 250 pozycji/katalog i 4000 węzłów chronią przed gigantycznymi katalogami.
- Wszystko mieści się w szerokości terminala (skracanie wielokropkiem, metadane wyrównane do prawej).

## 🤖 OpenCode — przerobiony pod Termiiiinal

OpenCode (v2) jest zintegrowany z Termiiiinalem przez nakładkę `bin/opencode` (w Termiiiinalu `PATH` zaczyna się od `bin/`, a `install.sh` linkuje ją też do `~/.local/bin/opencode`) oraz komendę `termiiiinal-opencode-sync`:

- **5 motywów OpenCode V2** generowanych 1:1 z palet Termiiiinala: `~/.config/opencode/themes/termiiiinal-{neon,matrix,sunset,ocean,retro}.json`. Motyw tła, tekstu, zaznaczenia, składni, Markdown i diffów pochodzi wprost z `themes.py`.
- **Pasek statusu z danymi normalnego shella** — plugin `termiiiinal-shell` (`~/.config/opencode/plugins/termiiiinal-shell/{index.ts,tui.ts}`) zastępuje `prompt.footer.status` paskiem:
  `gabeczkag@laptop · ~/projekt · fish · ⎇ main · ◈ OpenCode Go · ✻ DeepSeek 4.1 Flash` + tytuł sesji po prawej; na ekranie startowym dokłada `user@host · powłoka` do stopki. W wąskim oknie kolejno znikają model, provider, gałąź i nazwa powłoki — `user@host` i ścieżka zostają.
- **Automatyczna synchronizacja na żywo**: `cli.json` (`theme.name = "termiiiinal-<motyw>"`, `mode = "dark"`) jest scałany z Twoimi ustawieniami (nie nadpisuje `mouse`, `keybinds` itd.). Zmiana motywu w Termiiiinalu (`Ctrl+Shift+T`, `motywy`, kreator) od razu aktualizuje `cli.json`, więc działający OpenCode przełącza motyw na żywo. Uszkodzonego `cli.json` nie nadpisujemy — nakładka ostrzega i nadal uruchamia OpenCode.
- **Zgodność terminala z OpenCode**: obsługa `modifyOtherKeys` (`CSI > 4 ; 1 m` → `Shift+Enter` wysyła `CSI 27;2;13~`, czyli nowa linia w promptcie), `DEC 2026` (synchronized output — klatka rysowana dopiero po `?2026l`), tryb `2027` (grapheme clustering), odpowiedzi na `OSC 4` (paleta motywu), `CSI 14 t` / `CSI 16 t` (rozmiar okna/komórki w pikselach), przekazywanie pikseli w `TIOCSWINSZ`. Dzięki temu opencode działa w Termiiiinalu bez migotania i z poprawnym wieloliniowym promptem.

```bash
opencode                       # w Termiiiinalu: synchronizuje motyw + plugin i uruchamia OpenCode
opencode --version             # proste zapytania przechodzą bez dotykania konfiguracji
termiiiinal-opencode-sync      # ręczna synchronizacja z aktywnym motywem Termiiiinala
termiiiinal-opencode-sync matrix --print   # podgląd wygenerowanego motywu OpenCode (JSON)
```

## ⚡ Wydajność („mega zoptymalizowany”)

Pomiary na siatce **110×44** (okno 1240×1000, MesloLGS Nerd Font Mono 13 pt, `benchmark` bez pokazywania okna):

| Operacja | Przed optymalizacją | Teraz | Zysk |
|---|---:|---:|---:|
| Klatka z cache (pełny blit + warstwa dynamiczna) | ~1,0 ms | **~0,9 ms** | ~1,1× |
| `invalidate()` + ta sama treść | 9,5–20,7 ms | **~1,15 ms** | ~8–18× |
| Zmiana jednego wiersza (np. echo w shellu) | ~21 ms | **~1,3 ms** | ~16× |
| Pełny gęsty ekran TUI — zmienione wszystkie 44 wiersze | ~20,7 ms | **~7,7 ms** | ~2,7× |
| `render_tree` projektu | 3,8 ms | **0,70 ms** | ~5,4× |
| Pełne przerysowanie panelu drzewa (skan + wybór głębokości + ANSI → wiersze) | 7,7 ms | **1,5 ms** | ~5× |
| Feed VT: czysty ASCII | 4,3 MB/s | **~17 MB/s** | ~4× |
| Feed VT: surowa klatka OpenCode (18,5 kB) | ~8,3 ms | **~3,1 ms** | ~2,7× |

Co to daje:

- **Cache wierszowy + przyrostowy cache statyczny**: każdy wiersz terminala ma własny tile ARGB32 z migawką treści i numerem serii; przy zmianie treści rysowane są **tylko zmienione wiersze**, a cache statyczny jest aktualizowany punktowo (bez pełnego `paint` tła i bez przerysowywania reszty ekranu). Klatka z cache to zawsze pełny blit statycznego surface'u w bieżącym clipie GTK + warstwa dynamiczna (kursor, hover, zaznaczenie drzewa) — bezpiecznie przy expose, zmianie pełnego ekranu i resize.
- **Maska glifów A8 + całkowite offsety**: każdy glif (klaster, bold, italic) renderuje się raz przez Pango do maski alpha; rysowanie kolorowego tekstu to jedno szybkie `mask_surface` na komórkę (bez shaping'u Pango na klatkę). Cache kolorów truecolor i cache rozwiązanych atrybutów dla sąsiednich komórek eliminują powtarzane konwersje.
- **Jeden przebieg rysowania wiersza**: tła są scalane w poziome pasy i dokładane pod spód glifów operatorem `DEST_OVER`, więc zamiast osobnych pętli na tło i tekst jest jedna pętla po komórkach; podkreślenia/przekreślenia są rysowane zbiorczo.
- **Drzewo**: `display_width`, `_paint`, `_gradient` mają cache LRU; szybka ścieżka szerokości dla ASCII; `render_tree_adaptive` skanuje katalog **raz**, liczy wiersze dla głębokości bez renderowania i wybiera najgłębszą mieszczącą się wersję; `collect_git` poza repozytorium nie uruchamia w ogóle gita (sprawdza `.git` w górę), a w repo robi jedno `git status --branch` zamiast czterech procesów; linie ANSI drzewa trafiają do wierszy przez lekki parser SGR zamiast pełnego parsera VT.
- **Parser VT**: ciągi drukowalnego ASCII wpisywane są hurtowo przez `str`-owe cięcie i przypisanie slice'ów (z obsługą zawijania, przewijania i nadpisywania szerokich znaków), sekwencje CSI są dopasowywane jednym regexem, a najczęstsze SGR (`0`, `1`, `22`, `39`, `49`, `38;2;…`, `48;2;…`) mają bezpośrednie ścieżki bez `split`/pętli tokenów.
- **Cache layoutów Pango** dla glifów szerokich/emoji oraz **leniwy kreator**: przy pierwszym uruchomieniu shell nie startuje, dopóki nie zatwierdzisz konfiguracji; przy kolejnych start shell startuje od razu równolegle z drzewem.

## 🖥️ Terminal (shell)

- Prawdziwy **PTY** (`forkpty`) i shell (`$SHELL` / konfiguracja); rozmiar PTY ustawiany w dziecku przed `exec`, resize wysyła `SIGWINCH`.
- Własny parser **VT100/xterm**: kursory, obszary przewijania (używane do splitu), ekran alternatywny (`?1049`/`?47`/`?1047`), `DECSC/DECRC`, taby, `ICH/DCH/ECH/IL/DL/SU/SD`, `REP`, charset DEC Special Graphics.
- Kolory **ANSI 16 / 256 / truecolor**, bold, dim, italic, underline, double underline, inverse, hidden, strike, style kursora (`DECSCUSR`).
- **UTF-8 + emoji**: kolorowe emoji, ZWJ, VS16, flagi, znaki łączące, szerokie znaki, reflow.
- Odpowiedzi na zapytania: DA, DSR/CPR, DECRQM, **OSC 4 (paleta)**, OSC 10/11/12, **CSI 14/16 t (piksele)**, XTVERSION, kitty keyboard query, XTGETTCAP, OSC 52; prywatne OSC 7788 (drzewo), **7790 (motyw)**, **7791 (wybór motywu)**, **7792 (kreator konfiguracji)**.
- **Tryby zgodności z nowoczesnymi TUI**: `modifyOtherKeys` (`Shift+Enter`/`Ctrl+Enter`), `DEC 2026` synchronized output (odroczony redraw), `DEC 2027` grapheme clustering; rozmiar komórek w pikselach trafia też do `TIOCSWINSZ`.
- W fokusie shella: zaznaczanie, kopiowanie/wklejanie, środkowy przycisk, bracketed paste, raportowanie myszy (1000/1002/1003 + SGR 1006), fokus (1004), kółko myszy.
- **5 motywów**: Neon, Matrix, Sunset, Ocean, Retro; **rozmiar czcionki** `Ctrl+Shift++/-/0`; wiele okien `Ctrl+Shift+N`; pełny ekran `F11`.

## 🌐 Strona projektu (GitHub Pages)

Statyczna, samowystarczalna strona landing page jest w `docs/`:

- `docs/index.html` — strona w stylu **Claymorphism / educational-platform** (pastelowe kolory, grube 3px obramowania, offsetowe cienie, zaokrąglone karty 24px, Fredoka + Nunito): hero z podglądem terminala, funkcje, zrzut, interaktywny wybór motywów, OpenCode, tabela wydajności, instalacja i skróty,
- `docs/style.css` + `docs/app.js` — zero zależności zewnętrznych; lokalne czcionki Fredoka/Nunito (`docs/fonts/`, OFL), przełącznik 5 motywów podglądu terminala (te same palety co w aplikacji), kopiowanie poleceń, menu mobilne, automatyczne linki do repozytorium na GitHub Pages; kontrast tekstu min. 4.5:1 (WCAG AA),
- `docs/icon.svg`, `docs/screenshot.png`, `docs/.nojekyll`,
- `docs/install.sh` — samodzielny instalator dla `curl … | bash` (pobiera aplikację do `~/.local/share/termiiiinal` i uruchamia auto-instalator),
- `.github/workflows/pages.yml` — automatyczny deploy na GitHub Pages po pushu na `main`.

Strona jest w pełni **dla klienta** (bez technicznych badge'y typu GTK4/Python/VT100) i ma jedną komendę instalacji z auto-uruchomieniem:

```bash
curl -fsSL https://gabeczkag.github.io/termiiiinal/install.sh | bash
```

Publikacja: repozytorium jest podłączone do GitHuba; po pushu na `main` workflow publikuje stronę pod `https://gabeczkag.github.io/termiiiinal/`. Linki „GitHub” na stronie same wykrywają właściciela i nazwę repozytorium.

## 🚀 Uruchomienie

Najprościej — jedną komendą z sieci (auto-instalator pobiera aplikację i uruchamia się sam):

```bash
curl -fsSL https://gabeczkag.github.io/termiiiinal/install.sh | bash
termiiiinal
```

albo lokalnie z repozytorium:

```bash
cd /home/gabeczkag/betterterminalk
./bin/termiiiinal
```

albo po instalacji:

```bash
./install.sh        # auto-instalator: zależności, Nerd Font, gh, symlinki, OpenCode
termiiiinal
```

`install.sh` to **auto-instalator** (bez roota; `sudo` tylko gdy trzeba doinstalować pakiety):

- sprawdza Pythona + PyGObject/GTK4/Pango/Cairo i w razie braku doinstalowuje pakiet przez `pacman` / `apt-get` / `dnf` / `zypper`,
- jeśli nie ma żadnej czcionki Nerd Font, pobiera MesloLGS Nerd Font Mono (tylko wariant Mono) do `~/.local/share/fonts`,
- jeśli brakuje GitHub CLI, pobiera `gh` do `~/.local/bin`,
- tworzy symlinki, wpis w menu, ikonę, nakładkę `opencode` i synchronizuje motywy/plugin OpenCode.

Opcje: `--skip-deps`, `--skip-font`, `--skip-gh`, `--uninstall`, `--help`.

`install.sh` instaluje:
- `~/.local/bin/termiiiinal` → `bin/termiiiinal`,
- `~/.local/bin/termiiiinal-tree` → `bin/tree`,
- `~/.local/bin/termiiiinal-motyw` → `bin/motywy`,
- `~/.local/bin/termiiiinal-konfiguracja` → `bin/konfiguracja`,
- `~/.local/bin/termiiiinal-opencode-sync` → `bin/termiiiinal-opencode-sync`,
- `~/.local/bin/opencode` → `bin/opencode` (nakładka OpenCode; jeśli był tam inny link, zostaje zapisany jako `opencode.przed-termiiiinalem`, a zwykły plik nie jest nadpisywany),
- wpis w menu `~/.local/share/applications/termiiiinal.desktop`,
- ikonę `~/.local/share/icons/hicolor/scalable/apps/termiiiinal.svg`.

Odinstalowanie: `./install.sh --uninstall`.

### Wymagania
- Linux z GTK4 i Wayland lub X11 (testowane na CachyOS / KDE Plasma 6 / Wayland).
- Python 3.10+, PyGObject (`gi`) z GTK 4, Pango, PangoCairo, pycairo; opcjonalnie `git` i `xdg-utils`.
- Na Arch/CachyOS: `sudo pacman -S python-gobject gtk4 pango cairo python-cairo git`.
- Czcionka z ikonami: automatycznie pierwsza dostępna z listy MesloLGS Nerd Font Mono / MesloLGDZ / JetBrainsMono / FantasqueSansM / Hack / DejaVu Sans Mono / Noto Sans Mono.

## ⚙️ Opcje wiersza poleceń

```text
termiiiinal [opcje]

  --theme {neon,matrix,sunset,ocean,retro}   motyw (env TERMIIIINAL_THEME > config > neon)
  --font-size PT                             rozmiar czcionki (env TERMIIIINAL_FONT_SIZE > config > 13)
  --font RODZINA                             rodzina czcionki (domyślnie auto Nerd Font)
  --shell ŚCIEŻKA                            powłoka (domyślnie z configu / $SHELL)
  -d, --working-directory KATALOG            katalog startowy
  -e, --command CMD [ARGS...]                uruchom polecenie zamiast powłoki
  --tree / --no-tree                         drzewo + shell albo tylko terminal (domyślnie z configu)
  --configure                                otwórz kreator konfiguracji przy starcie
  --version                                  wersja
  -h, --help                                 pomoc
```

Przykłady:

```bash
termiiiinal
termiiiinal --configure
termiiiinal --no-tree
termiiiinal --theme matrix --font-size 15
termiiiinal -d ~/Dokumenty
termiiiinal -e fish -c 'tree --static -L 2; sleep 3'
```

## ⌨️ Skróty klawiszowe (shell)

| Skrót | Działanie |
|---|---|
| `F6` | przełącz fokus drzewo ↔ shell (gdy drzewo widoczne) |
| `Ctrl+Shift+C` / `Ctrl+Insert` | kopiuj zaznaczenie |
| `Ctrl+Shift+V` / `Shift+Insert` | wklej ze schowka |
| `Ctrl+Shift+A` | zaznacz wszystko |
| `Ctrl+Shift+K` | wyczyść historię |
| `Shift+PageUp` / `Shift+PageDown` | przewijanie historii |
| `Ctrl+Shift+Home` / `Ctrl+Shift+End` | początek / koniec historii |
| `Ctrl+Shift+N` / `Ctrl+Shift+W` | nowe okno / zamknij okno |
| `Ctrl+Shift+T` | następny motyw (zapisuje w configu) |
| `Ctrl+Shift++` / `Ctrl+Shift+-` / `Ctrl+Shift+0` | rozmiar czcionki — działa od razu i zapisuje się |
| `F11` / `Ctrl+Shift+F` | pełny ekran |
| Środkowy przycisk myszy | wklej (primary / schowek) |

W kreatorze i wyborze motywu: `↑↓`/`Tab` wybór, `←→` zmiana, `Enter` zatwierdź, `Esc` anuluj, `Ctrl+Shift++/-/0` czcionka na żywo, mysz klikalna.

## 🎨 Motywy

| Nazwa | Klimat |
|---|---|
| `neon` | granat, cyjan, fiolet (domyślny) |
| `matrix` | czerń, neonowa zieleń |
| `sunset` | śliwka, róż, pomarańcz |
| `ocean` | głębia, turkus, błękit |
| `retro` | CRT, bursztyn |

Motyw zmienia paletę terminala (16 + 256 + truecolor), kursor, zaznaczenie, tło, drzewo, nagłówki kreatora i hover.

## 🧱 Struktura projektu

```text
betterterminalk/
├── bin/
│   ├── termiiiinal              # launcher aplikacji
│   ├── tree                     # drzewo: panel w Termiiiinalu / statyczne poza nim
│   ├── motywy                   # wybór/lista/zmiana motywu (OSC 7790/7791)
│   ├── konfiguracja             # otwiera kreator (OSC 7792)
│   ├── opencode                 # nakładka: sync motywu/pluginu + uruchomienie prawdziwego opencode
│   └── termiiiinal-opencode-sync # synchronizacja motywów i pluginu OpenCode z Termiiiinalem
├── termiiiinal/
│   ├── __init__.py              # nazwa, wersja, ID aplikacji
│   ├── __main__.py              # python3 -m termiiiinal
│   ├── app.py                   # aplikacja GTK4, CLI, config, motywy, czcionka (sync OpenCode)
│   ├── config.py                # ~/.config/termiiiinal/config.json (pierwsze uruchomienie)
│   ├── opencode.py              # generowanie motywów OpenCode V2 + sync cli.json/pluginu
│   ├── opencode_assets/
│   │   └── termiiiinal-shell/   # plugin TUI OpenCode: {index.ts, tui.ts} (bez JSX)
│   ├── setupui.py               # ekrany kreatora konfiguracji i wyboru motywu (ANSI + regiony)
│   ├── window.py                # split drzewo+shell, overlaye, fokus, klawiatura, mysz
│   ├── widget.py                # render Pango/Cairo z cache warstwy statycznej, wejście
│   ├── vt.py                    # silnik VT100/xterm + bufor + scrollback + OSC 7788–7792
│   ├── pty_session.py           # sesja PTY (forkpty + GLib I/O + resize + piksele)
│   ├── fancytree.py             # renderer drzewa ANSI + regiony klikalne + CLI `tree`
│   ├── nerd_icons.py            # 121 glifów Nerd Font / Font Awesome
│   └── themes.py                # 5 palet motywów
├── assets/fontawesome/LICENSE.txt
├── icons/termiiiinal.svg
├── docs/screenshot.png
├── tests/
│   ├── test_vt.py               # 60 testów silnika VT (bez GTK)
│   ├── test_fancytree.py        # 42 testy drzewa (struktura, kolory, regiony, TUI, git, adaptive)
│   ├── test_config_setup.py     # 23 testy configu, kreatora, ekranu motywów i komend
│   └── test_opencode.py         # 10 testów integracji OpenCode (motywy, plugin, cli.json, nakładka)
├── termiiiinal.desktop
├── install.sh
└── README.md
```

## 🧪 Testy

```bash
python3 -m unittest discover -s tests -v
```

- **135 testów** bez wyświetlacza: 60 VT (m.in. OSC 4/10/11/12, OSC 7788–7792, CSI 14/16 t, modifyOtherKeys, tryby 2026/2027, DA/DSR/DECRQM, emoji, reflow, szybkie ścieżki ASCII/CSI/SGR, zawijanie i przewijanie ciągów), 42 drzewa (nagłówek full-width z `user@host` i powłoką, breadcrumb, regiony `cd`/`open`/`shell`, TUI OSC 7788, `--static`, szerokości, `render_tree_adaptive`, git bez procesu poza repo), 23 config/kreator/motywy (pierwsze uruchomienie, zapis/odczyt/sanitacja JSON, cykle wartości, regiony i kolumny klikalne, komendy `motywy`/`konfiguracja` z OSC), 10 OpenCode (kompletność motywów V2, sync `cli.json` z zachowaniem ustawień, idempotencja, zły JSON, wykrywanie prawdziwego binarki, assety pluginu).
- Testy integracyjne logiki okna (bez pokazywania okna, na tymczasowym `XDG_CONFIG_HOME`): **43/43** pierwsza konfiguracja + live podgląd motywu/czcionki/układu/powłoki + komendy `motywy`/`konfiguracja`; **17/17** pasek z danymi shella, sync OpenCode na starcie i przy zmianie motywu, env `TERMIIIINAL_SHELL`, piksele/paleta VT, `Shift+Enter` z modifyOtherKeys, nakładka `opencode`; **8/8** live zmiana czcionki (skrót, kreator, anulowanie); **7/7** restart powłoki ze zmiany konfiguracji; **27/27** split/klawiatura/mysz/resize; **12/12** fish; **6/6** `--no-tree`; **5/5** ekran alternatywny.
- Integracja OpenCode sprawdzona też na żywo (headless): `opencode --standalone` w symulowanym PTY Termiiiinala ładuje motyw `termiiiinal-sunset` i plugin `termiiiinal-shell` (15 pluginów, zero błędów), pokazuje `gabeczkag@laptop · /tmp/opencode` w pasku promptu, `gabeczkag@laptop · fish` w stopce ekranu startowego, a `Shift+Enter` wstawia nową linię w promptcie.
- Benchmark (110×44): pełna tabela wyników w sekcji „Wydajność” powyżej (klatka z cache ~0,9 ms, jeden zmieniony wiersz ~1,3 ms, pełny gęsty ekran TUI ~7,7 ms, drzewo 0,70 ms, panel drzewa 1,5 ms). Weryfikacja cache wierszowego (15 scenariuszy: drzewo, wybór/hover, nawigacja, ekran alternatywny, zmiana wiersza/atrybutów, emoji, zaznaczanie, motyw, resize, powrót z alt screen) daje piksel-w-piksel identyczny wynik jak render od zera, a pełny redraw z czystym cache (symulacja expose/GTK) maluje cały ekran bez pozostawiania pustych obszarów.

## 📝 Uwagi

- Ikony w drzewie to glify **Nerd Fonts** (Font Awesome, Devicons, Seti UI) wbudowane w czcionkę terminala; ikona aplikacji używa `rocket` z Font Awesome Free 6 (CC BY 4.0 / SIL OFL 1.1 / MIT) — licencja w `assets/fontawesome/LICENSE.txt`.
- Terminal nie renderuje obrazów (Sixel/Kitty graphics) — obsługuje tekst, kolory 24-bit i kolorowe emoji.
- Kliknięcie pliku otwiera go przez GIO / `xdg-open` (potrzebne domyślne aplikacje systemowe).
- W trybie split wyjście shella przewija się w dolnym panelu (bez osobnego scrollbacku poza panel); pełny scrollback 5000 linii dostępny jest w trybie `--no-tree`.
- `tree` w Termiiiinalu odświeża panel drzewa; statyczne wypisanie wymusisz flagą `--static` (albo przekierowaniem wyjścia, np. `tree > plik`).
