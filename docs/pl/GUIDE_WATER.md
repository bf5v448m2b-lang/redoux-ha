# Przewodnik po ogrzewaniu wodnym

Ogrzewanie podłogowe lub grzejniki wodne, od zakupu do rzeczywistego sterowania. Grzejniki elektryczne: [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## 1. Czego potrzebujesz

Potrzebujesz Home Assistant 2026.12 lub nowszego. Twoje urządzenia są już do niego dodane i przypisane do obszarów (pokoi).

![Zasada działania: termometry i głowice informują integrację, a ona steruje głowicami i przekaźnikiem](../../custom_components/chauffage_predictif/schemas/pl/principe.svg)

- Dongle Zigbee, na przykład SONOFF ZBDongle-E.
- Termometr w każdym pokoju, na wysokości około 1,5 m, z dala od bezpośredniego słońca, okien i ogrzewania. Wybieraj modele na baterie AA lub AAA, bo zastąpisz je akumulatorkami: SONOFF SNZB-02B lub SNZB-02DR2 (AAA).
- Głowica termostatyczna Zigbee na każdy grzejnik lub każdą pętlę ogrzewania podłogowego, na przykład SONOFF TRVZB (3 baterie AA).
- Przekaźnik, podłączony zamiast termostatu pokojowego. Który wybrać, przeczytasz w instrukcji kotła:

| Wejście termostatu w kotle | Przekaźnik |
|---|---|
| Styk bezpotencjałowy, bez napięcia (najczęstszy przypadek) | SONOFF MINI-ZBD |
| 230 V | SONOFF ZBMINIR2 (z przewodem neutralnym) |

W razie wątpliwości zapytaj instalatora: przekaźnik 230 V podłączony do wejścia niskonapięciowego niszczy płytę kotła.

Szczegóły, monitorowanie gazu i pułapki: [WATER_HARDWARE.md](WATER_HARDWARE.md).

### Bezpieczeństwo

Odwilż steruje twoim ogrzewaniem. Nie zastępuje zabezpieczeń instalacji: muszą one pozostać na miejscu i działać bez Home Assistant (zabezpieczenie kotła przed przegrzaniem, termostat bezpieczeństwa podłogówki, zawór bezpieczeństwa). Komputer może się zawiesić, styki przekaźnika mogą się skleić, łączność radiowa może zaniknąć.

Instalujesz i używasz tej integracji na własną odpowiedzialność, bez gwarancji. W razie wątpliwości co do kotła poradź się instalatora.

- Podłącz przekaźnik zamiast termostatu pokojowego, do wejścia przewidzianego przez producenta (styk bezpotencjałowy). Nigdy nie podłączaj go do zasilania elektrycznego kotła.
- Wybierz przekaźnik, który po powrocie prądu pozostaje wyłączony (styk rozwarty).
- Ogrzewanie podłogowe: ogranicz temperaturę wody zasilającej do około 35 °C, na kotle lub zaworem mieszającym. Termostat bezpieczeństwa podłogówki połącz z powrotem szeregowo z przekaźnikiem.
- Pozwól kotłowi samodzielnie regulować temperaturę wody i zachowaj jego zabezpieczenia. Nie wymuszaj ręcznie jego pracy, gdy działa sterowanie.
- Pompa obiegowa, która pompuje przy wszystkich zamkniętych zaworach, zużywa się i może się przegrzać. Potrzebny jest zawór upustowy (by-pass) albo grzejnik bez głowicy, chyba że kocioł sam zatrzymuje pompę.

![Kocioł zachowuje wewnętrzne zabezpieczenie; termostat podłogówki jest połączony szeregowo z przekaźnikiem](../../custom_components/chauffage_predictif/schemas/pl/securite.svg)

## 2. Instalacja

W **Ustawienia, Marketplace** dodaj repozytorium z linku: `https://github.com/bf5v448m2b-lang/redoux-ha`. Marketplace może poprosić o połączenie z kontem GitHub. Zainstaluj „Warm Spell (Redoux)”, potem uruchom ponownie Home Assistant, jeśli o to poprosi.

## 3. Pytania kreatora

**Ustawienia, Urządzenia oraz usługi, Dodaj integrację**, „Warm Spell (Redoux)”: 15 minut. Na każdym ekranie możesz się cofnąć bez utraty wpisanych danych.

Niektóre ekrany tylko wyjaśniają: przeczytaj i zatwierdź. Na tych trzeba coś wybrać:

1. „Witamy”: zostaw zaznaczone **Zacznij od obserwacji (zalecane)**.
2. „Twoje oczekiwania”: ogrzewanie podłogowe lub grzejniki wodne. O roletach: [SHUTTERS.md](SHUTTERS.md).
3. „Bezpieczeństwo: przeczytaj, zanim przejdziesz dalej”: przeczytaj, potem zaznacz pole.
4. „Kocioł”: wybierz jego przekaźnik albo **Kocioł działa sam**. Jeśli przekaźnik ma wewnętrzny timer, zaznacz **Włącz awaryjne wyłączanie**.
5. „Głowice termostatyczne”: zostaw znalezione wartości.
6. „Serwis pogodowy”: wybierz prognozę.
7. „Temperatury początkowe”: Komfort, Eko, Nieobecność, Ochrona przed mrozem.
8. „Znalezione pokoje”: odznacz te, które dodasz później.
9. „Pokój 1 z N” i następne: nazwa, termometr, głowice, okna.
10. „Twoje strefy ogrzewania”: wybierz **Jedna strefa dla wszystkich pokoi**, jeśli godziny są wszędzie takie same.
11. „Kalendarz wyjątków”: **Utwórz kalendarz „Ogrzewanie” na twoje wyjątki (zalecane)**.
12. „Opcje”: zostaw proponowane wybory. Wszystko zmienisz potem na stronie **Funkcje**.

![Włączony przekaźnik zwiera swój styk i kocioł się uruchamia](../../custom_components/chauffage_predictif/schemas/pl/chaudiere.svg)

Gotowe, gdy w pasku bocznym pojawi się **Odwilż**.

## 4. Ustaw tydzień

1. Otwórz **Odwilż** w pasku bocznym, na stronie **Program**. Proponowany tydzień już tam jest.
2. Dotknij półgodzin, w których ma być ciepło, lub przesuń po nich palcem. Pomarańczowe: Komfort. Reszta: Eko.
3. Naciśnij **Zapisz**. Bez tego w domu działa tylko ochrona przed mrozem. Za pierwszym razem użyj konta administratora Home Assistant.

Gotowe, gdy karta „Na jakim etapie jesteś?” na stronie **Start** nie prosi już o zapisanie tygodnia.

## 5. Poczekaj na 3 dni symulacji

Integracja wszystko oblicza, ale niczego nie włącza ani nie wyłącza. Twoje obecne ogrzewanie działa dalej.

Na stronie integracji otwórz **Konfiguruj**, potem **Tryb działania** i zaznacz **Przejdź do symulacji**.

![Etap 2 z 3: symulacja bez sterowania](../../custom_components/chauffage_predictif/schemas/pl/trois_temps_simulation.svg)

Karta „Na jakim etapie jesteś?” pokazuje, ile czasu zostało. Na stronie **Pokoje** wiersz „Dlaczego?” wyjaśnia każdą decyzję: jeśli wydaje się bez sensu, najpierw sprawdź termometr.

## 6. Wykonaj próby

Na miejscu, w ogrzanym domu.

1. Przekaźnik wyłączony (styk rozwarty), jedna głowica otwarta: kocioł nie grzeje.
2. Przekaźnik włączony (styk zwarty), jedna głowica otwarta: kocioł uruchamia się w ciągu kilku minut, a rura doprowadzona do pokoju robi się gorąca.
3. Tuż po grzaniu, przy wyłączonym przekaźniku i wszystkich zamkniętych głowicach: jeśli pompa obiegowa pracuje jeszcze dłużej niż kilka minut, sprawdź, czy woda może przepływać (by-pass lub grzejnik bez głowicy).
4. Odłącz zasilanie przekaźnika, a potem je przywróć: przekaźnik musi pozostać wyłączony.
5. Ogrzewanie podłogowe: podczas grzania temperatura wody zasilającej nie przekracza ustawionego limitu.
6. Jeśli twój przekaźnik ma wewnętrzny timer, włącz awaryjne wyłączanie przekaźnika (Konfiguruj, Kocioł), a potem zatrzymaj Home Assistant podczas grzania: przekaźnik musi wyłączyć się sam w ustawionym czasie.

Próbę głowic wykonasz potem w Konfiguruj, Próba głowic. Zaznacz **Jestem blisko grzejników i mogę ich dotknąć**, wybierz głowice, zatwierdź. Każda musi zacząć grzać w ciągu 3 minut, a potem się zamknąć.

![Próba otwiera głowicę, która musi zacząć grzać w ciągu 3 minut, a potem wraca do poprzedniego stanu](../../custom_components/chauffage_predictif/schemas/pl/essai_tetes.svg)

Potem przez 30 minut sprawdzaj, czy żadna głowica nie zamyka się sama, gdy grzejnik jest gorący. Nie rób tej próby w zimnym domu: przy korekcie temperatury −6 °C głowica, która mierzy 11 °C, uznaje, że jest 5 °C, i już się nie zamyka.

## 7. Włącz rzeczywiste sterowanie

Najpierw zatrzymaj dotychczasowy system ogrzewania.

1. **Konfiguruj**, **Uruchomienie**: próbę i 3 dni integracja sprawdza sama. Resztę zaznacz tylko wtedy, gdy to prawda.
2. Strona **Ustawienia**: włącz **Rzeczywiste sterowanie**.

![Cztery warunki, zanim włączysz rzeczywiste sterowanie](../../custom_components/chauffage_predictif/schemas/pl/mise_en_service.svg)

Gotowe, gdy karta „Na jakim etapie jesteś?” pokazuje „Etap 3 z 3: sterowanie”. Aby się wycofać, wyłącz **Rzeczywiste sterowanie**. Odwilż wyłącza wtedy kocioł i nic więcej nie wysyła: uruchom ponownie dotychczasowe ogrzewanie.

## 8. Gdy coś nie działa

| Objaw | Prawdopodobna przyczyna | Co zrobić |
|---|---|---|
| „Brak pomiaru temperatury” | Słaba bateria termometru | Wymień baterię. |
| W strefie działa ochrona przed mrozem | Tydzień nie został zapisany | **Program**, **Zapisz**. |
| „Głowica nie przeszła próby” | Głowica poza zasięgiem | Powtórz próbę z bliska albo potwierdź na ekranie **Uruchomienie**. |
| Pompa obiegowa pracuje po grzaniu | Woda nie ma którędy płynąć | Dodaj by-pass lub grzejnik bez głowicy. |
| „Ogrzewanie zablokowane ze względów bezpieczeństwa” | Grzanie nie podnosi temperatury | Sprawdź kocioł, zawory i termometry, potem **Odblokuj**. |
| Zimny dom: głowice już się nie zamykają | Zbyt duża ujemna korekta | Podnieś temperaturę Nieobecność lub zmniejsz korektę. |

Dalej: [DAILY_USE.md](DAILY_USE.md).
