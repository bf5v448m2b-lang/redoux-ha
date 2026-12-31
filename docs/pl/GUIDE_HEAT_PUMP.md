# Przewodnik po pompie ciepła powietrze-powietrze

Jednostki ścienne lub przypodłogowe („splity”): zimą ogrzewanie, a latem klimatyzacja, jeśli chcesz. Inne rodzaje ogrzewania: [GUIDE_WATER.md](GUIDE_WATER.md), [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

> Ten typ ogrzewania był testowany w symulacji, ale nigdy na prawdziwym urządzeniu. Zanim powierzysz Odwilży swoje jednostki, przejrzyj jej decyzje i miej pilota pod ręką.

## 1. Czego potrzebujesz

Home Assistant 2026.12 lub nowszy, z urządzeniami przypisanymi do obszarów (pokoi).

![W każdym przypadku dongle Zigbee i termometr w każdym pokoju; do pompy ciepła jednostki połączone z Home Assistant](../../custom_components/chauffage_predictif/schemas/pl/prerequis_pac.svg)

- Jednostki widoczne w Home Assistant jako termostaty. Nadaje się każda marka, jeśli jej integracja pozwala je włączać, wyłączać i ustawiać.
- Termometr w każdym pokoju, na wysokości około 1,5 m, z dala od bezpośredniego słońca i nadmuchu jednostki. Czujnik w jednostce mierzy powietrze blisko sufitu: Odwilż uczy się tej różnicy i koryguje temperaturę zadaną.

### Bezpieczeństwo

Odwilż działa jak pilot. Zabezpieczenia pompy ciepła pozostają w urządzeniu i działają bez Home Assistant.

- Jeśli Home Assistant lub internet przestanie działać, każda jednostka zachowuje ostatnie ustawienie. Nic nie wyłączy jej za ciebie.
- Konserwację, podłączenie i czynnik chłodniczy zostaw fachowcowi.

Instalujesz i używasz tej integracji na własną odpowiedzialność, bez gwarancji.

## 2. Połącz jednostki z Home Assistant

### Nowsze jednostki Daikin: przez Onecta

Tak zwykle łączy się jednostki FTXA-C (Stylish). Ich wbudowany moduł Wi-Fi, w wersjach znanych do dziś (do 2.6.3), nie pozwala na żadne bezpośrednie sterowanie przez twoją sieć. Polecenia idą przez internet.

![Polecenia idą z Odwilży do Home Assistant, do serwerów Daikin, a potem do jednostek; stan wraca tą samą drogą](../images/pl/pac_liaison.svg)

1. W aplikacji Onecta dodaj każdą jednostkę. Użyj sieci Wi-Fi 2,4 GHz i hasła bez znaków specjalnych.
2. Załóż konto na `developer.cloud.daikineurope.com`, z tym samym adresem i tym samym sposobem logowania co w Onecta.
3. Na tej stronie utwórz aplikację. Adres zwrotny: `https://my.home-assistant.io/redirect/oauth`. Zapisz identyfikator i sekret, nikomu ich nie podawaj.
4. W Marketplace w Home Assistant zainstaluj „Daikin Onecta”, wersję 6 lub nowszą, potem uruchom ponownie Home Assistant.
5. **Ustawienia, Urządzenia oraz usługi, Dodaj integrację**, „Daikin Onecta”: wpisz identyfikator i sekret, potem zezwól na dostęp.

Gotowe, gdy każda jednostka jest widoczna i zmienia temperaturę z Home Assistant.

Daikin dopuszcza 200 połączeń dziennie. Odczyt stanu jednostek zużywa około połowy, przy fabrycznych ustawieniach integracji. Odwilż wykorzystuje na swoje polecenia najwyżej 60 i zachowuje z nich 10 na otwarte okna i mróz. Zmiana zrobiona pilotem może pojawić się dopiero po 10 do 30 minutach.

### Inne jednostki

Niektórymi starszymi jednostkami Daikin i jednostkami innych marek można sterować bezpośrednio przez twoją sieć. To szybsze i działa bez internetu. Wypróbuj integrację swojej marki w Home Assistant.

Wersję Wi-Fi, czyli „firmware”, odczytasz w aplikacji Onecta, w informacjach o jednostce, a po połączeniu jednostki także na stronie urządzenia w Home Assistant.

## 3. Wyłącz inne harmonogramy

1. Wyłącz harmonogramy w aplikacji producenta i timery w każdym pilocie (pomarańczowa kontrolka). Odwilż nie widzi tych timerów.
2. Wyłącz czujnik ruchu („inteligentne oko”) w każdej jednostce Daikin: po 20 minutach bez ruchu przesuwa temperaturę o 2 °C przy ogrzewaniu i o 1 lub 2 °C przy klimatyzacji, a Home Assistant nic o tym nie wie.
3. Wyłącz tryb wakacyjny w Onecta. Na czas swojej nieobecności używaj w programie trybu **Nieobecność**.
4. Poproś instalatora, aby nie włączał funkcji „priorytet pomieszczenia”. Po włączeniu o trybie decyduje tylko jedna jednostka.

Jednostki podłączone do tej samej jednostki zewnętrznej razem grzeją albo razem chłodzą. Tryb narzuca ta, którą włączono pierwszą. Dlatego przed zmianą trybu Odwilż wyłącza wszystkie jednostki.

![Przy przejściu z chłodzenia na ogrzewanie wszystkie jednostki się wyłączają, a potem potrzebne włączają ogrzewanie](../images/pl/pac_un_mode.svg)

Migająca kontrolka na jednostce włączonej w przeciwnym trybie to nie awaria: jednostka czeka.

## 4. Instalacja i pytania kreatora

Zainstaluj „Warm Spell (Redoux)” tak jak w [rozdziale 2 przewodnika po grzejnikach elektrycznych](GUIDE_ELECTRIC.md#2-instalacja). Potem **Ustawienia, Urządzenia oraz usługi, Dodaj integrację**, „Warm Spell (Redoux)”: 15 minut.

1. „Witamy”: zostaw zaznaczone **Zacznij od obserwacji (zalecane)**.
2. „Twoje oczekiwania”: **Pompa ciepła powietrze-powietrze (klimatyzatory split)**.
3. „Bezpieczeństwo: przeczytaj, zanim przejdziesz dalej”: przeczytaj, potem zaznacz pole.
4. „Pokój 1 z N” i następne: nazwa, termometr, **Jednostki wewnętrzne w tym pokoju**, okna.
5. „Jednostka zewnętrzna”: zostaw pole niezaznaczone, jeśli wszystkie jednostki wewnętrzne są podłączone do tej samej jednostki zewnętrznej.
6. Na pozostałych ekranach zostaw proponowane wybory.

Następnie otwórz **Odwilż** w pasku bocznym, na stronie **Program**. Dotknij półgodzin Komfortu, potem **Zapisz**. Bez tego w domu działa tylko ochrona przed mrozem. Za pierwszym razem użyj konta administratora Home Assistant.

## 5. Symulacja, próby, sterowanie

1. **Konfiguruj**, **Tryb działania**, zaznacz **Przejdź do symulacji**. Przez 3 dni Odwilż zapisuje, co by zrobiła. W tym czasie nadal ustawiasz jednostki samodzielnie.
2. Czytaj stronę **Pompa ciepła**: tryb, wiersz dla każdej jednostki z uzasadnieniem, dzisiejsze polecenia i dziennik.
3. **Konfiguruj**, **Próba jednostek**, gdy na zewnątrz jest poniżej 24 °C i żadna jednostka nie chłodzi. Bądź przy jednostkach, aby poczuć ciepłe powietrze.
4. **Konfiguruj**, **Uruchomienie**: zaznacz wyłączone harmonogramy, jeśli to prawda.
5. Strona **Ustawienia**: włącz **Rzeczywiste sterowanie**.

![Próba każe jednostce grzać; jednostka pokazuje otrzymane polecenie, a potem wraca do poprzedniego stanu](../../custom_components/chauffage_predictif/schemas/pl/essai_pac.svg)

Aby się wycofać, wyłącz **Rzeczywiste sterowanie**: jednostki zachowują ostatnie ustawienie, a zmieniasz je ty.

### Pilota możesz używać jak dotąd

| Co zmieniasz | Co robi Odwilż |
|---|---|
| Wyłączenie | Jednostka pozostaje wyłączona do następnego Komfortu albo do chwili, gdy ją włączysz. |
| Tryb | Zachowuje go i reguluje tylko temperaturę. Przejmuje sterowanie na początku nieobecności albo po 2 godzinach, jeśli przez ten tryb w którymś pokoju brakuje ciepła lub chłodu. |
| Tryb automatyczny | Po 3 minutach włącza ogrzewanie lub klimatyzację: automatyka producenta sama zmieniałaby tryb. |
| Temperatura, różnica najwyżej 1 °C | Zachowuje ją do następnej zmiany w programie. |
| Temperatura, różnica ponad 1 °C | Po 3 minutach przywraca swoją temperaturę zadaną. |
| Wentylator | Zachowuje twoje ustawienie. |
| Maksymalna moc (Powerful) | Czeka, aż się skończy. |

- Przez Onecta Odwilż widzi twoją zmianę z opóźnieniem do 10 minut w dzień i do 30 minut w nocy. Te 3 minuty liczą się od chwili, gdy ją zobaczy. Jeśli w tym samym momencie wyśle polecenie, ustaw pilota jeszcze raz.
- Różnicę liczy się względem temperatury wysłanej do jednostki, widocznej w Home Assistant. Często jest ona wyższa niż temperatura w pokoju: jednostka mierzy powietrze blisko sufitu.
- Przy każdym naciśnięciu przycisku pilot może wysłać wszystkie swoje ustawienia. Najpierw spójrz na jego ekran.
- **Oddaj sterowanie Odwilży**, na stronie **Pompa ciepła**, kasuje wszystkie twoje wybory.
- **Wznów przy Komforcie** jest na początku włączone. Po wyłączeniu jednostka czeka, aż ją włączysz, a po 24 godzinach dostajesz przypomnienie, jeśli pokój wymaga ogrzewania.
- **Sterowane jednostki**: wyłącz przełącznik jednostki, a Odwilż nic już do niej nie wyśle, nawet przy silnym mrozie.
- **Cichy wentylator** wybiera najcichszą prędkość od 22:00 do 7:00. Nie zmienia prędkości, którą wybierzesz samodzielnie.
- Gdy w pokoju jest poniżej 8 °C, sterowana jednostka zawsze włącza ogrzewanie.

## 6. Zima i lato

### Zimą

Każda jednostka zaczyna grzać przed wybraną godziną, a potem utrzymuje temperaturę zadaną z mniejszą mocą. Wyłącza się, gdy w pokoju jest o 1 °C więcej, niż trzeba. Podczas odszraniania przez kilka minut nie ma ciepłego powietrza: to normalne.

### Latem

Klimatyzacja jest na początku wyłączona. Włącz ją na stronie **Funkcje**, potem ustaw Komfort i Eko na stronie **Pompa ciepła** (na początku 26 i 28 °C). Ta sama siatka działa przez cały rok: latem Komfort oznacza chłód. Podczas nieobecności zapisanej w kalendarzu nic nie pracuje.

Wolisz włączać ją samodzielnie? Wyłącz **Automatyczne włączanie**: Odwilż utrzymuje wtedy temperaturę jednostek, które włączysz pilotem.

Nie wietrz, gdy klimatyzacja pracuje. Jednostki FTXA-C nie wykrywają otwartego okna. Jeśli wskażesz w pokoju czujnik otwarcia okna, jednostka wyłącza się po 2 minutach i włącza ponownie po zamknięciu okna. Bez niego Odwilż powiadamia cię, gdy pokój przestaje się chłodzić.

Jeśli Odwilż steruje też twoimi [roletami](SHUTTERS.md), zamyka je, zanim włączy klimatyzację.

Nie włączasz tej funkcji? Klimatyzacją sterujesz wtedy tylko ty, razem z temperaturą. Odwilż wyłącza ją tylko wtedy, gdy przy chłodnej pogodzie któryś pokój wymaga ogrzewania.

### W okresie przejściowym

Między ogrzewaniem a klimatyzacją Odwilż czeka 6 godzin. Jeśli rano działało ogrzewanie, na chłód trzeba więc czasem poczekać do wieczora: zamknij rolety albo wywietrz. Jeśli średnia prognozowana na 24 godziny jest niższa niż 10 °C, Odwilż nie włącza klimatyzacji, nawet w nasłonecznionym pokoju, a ogrzewanie nie czeka.

## 7. Ograniczenia

- Do dziś żadnej próby na prawdziwym urządzeniu. Model domu użyty w testach jest prosty.
- Przez Onecta polecenie zależy od internetu i serwerów Daikin. Otwarte okno nie wyłącza jednostki od razu.
- Jednostka zewnętrzna obsługująca kilka jednostek wewnętrznych nie schodzi do bardzo małej mocy. Wiosną i jesienią może pracować krótkimi cyklami. Odwilż włącza tylko te pokoje, które tego wymagają.
- Czujnik termiczny w FTXA, który wykrywa ciepłe i zimne miejsca w pokoju, pomaga jednostce kierować powietrze. Onecta nie przekazuje tej mapy, a Odwilż nie zmienia kierunku nadmuchu.
- Pokój bez pomiaru temperatury nie jest klimatyzowany. Zimą jego jednostka reguluje sama.

| Objaw | Prawdopodobna przyczyna | Co zrobić |
|---|---|---|
| Kontrolka miga, brak nadmuchu | Inna jednostka pracuje w przeciwnym trybie | Ustaw je w tym samym trybie. |
| „Jednostka nie wykonuje poleceń” | Połączenie lub harmonogram producenta | Wypróbuj pilota, potem sprawdź połączenie i harmonogramy. |
| „Jednostka jest niedostępna od ponad godziny” | Wi-Fi, zasilanie lub serwery producenta | Sprawdź Onecta, potem Wi-Fi. |
| „Osiągnięto dzienny limit poleceń” | Inny program zmienia ustawienia | Wyłącz go. O północy wszystko wraca do normy. |

Dalej: [DAILY_USE.md](DAILY_USE.md).
