# Przewodnik po grzejnikach elektrycznych

Jeden przekaźnik na grzejnik, od zakupu do rzeczywistego sterowania. Ogrzewanie wodne (podłogówka, kocioł): [GUIDE_WATER.md](GUIDE_WATER.md). Pompa ciepła powietrze-powietrze: [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).

## 1. Czego potrzebujesz

Home Assistant 2026.12 lub nowszy, z urządzeniami przypisanymi do obszarów (pokoi).

![W każdym przypadku dongle Zigbee i termometr w każdym pokoju; do grzejników jeden przekaźnik Zigbee na grzejnik](../../custom_components/chauffage_predictif/schemas/pl/prerequis_electrique.svg)

- Dongle Zigbee, na przykład SONOFF ZBDongle-E.
- Termometr w każdym pokoju, na wysokości około 1,5 m, z dala od bezpośredniego słońca, okien i grzejnika. Wybieraj modele na baterie AA lub AAA, bo zastąpisz je akumulatorkami: SONOFF SNZB-02B lub SNZB-02DR2 (AAA).
- Przekaźnik Zigbee na każdy grzejnik, dobrany do jego mocy:

| Grzejnik | Przekaźnik |
|---|---|
| Do 1500 W | SONOFF ZBMINIR2 (10 A, z przewodem neutralnym) |
| Do 2500 W | SONOFF MINI-ZB1GS (16 A) |
| Podłączony do gniazdka | gniazdko SONOFF S60ZBTPF (16 A, typ francuski) |

Grzejnik grzeje godzinami bez przerwy: zostaw zapas. Model 2000 W pobiera 8,7 A. Nie używaj listw zasilających ani przedłużaczy.

### Bezpieczeństwo

Odwilż steruje twoim ogrzewaniem. Nie zastępuje zabezpieczeń instalacji: muszą one pozostać na miejscu i działać bez Home Assistant (zabezpieczenie grzejnika przed przegrzaniem). Komputer może się zawiesić, styki przekaźnika mogą się skleić, łączność radiowa może zaniknąć.

Instalujesz i używasz tej integracji na własną odpowiedzialność, bez gwarancji. W razie wątpliwości co do instalacji poradź się elektryka.

- Ustaw termostat każdego grzejnika na stałą temperaturę, wyższą niż twoja temperatura Komfort: na przykład 23 °C. Temperaturę reguluje przekaźnik; jeśli jego styki się skleją, termostat grzejnika wyłączy grzanie przy 23 °C.
- Przekaźnik musi wytrzymać prąd grzejnika, z zapasem: nie przekraczaj 80% prądu podanego na przekaźniku. Prąd = moc ÷ 230.
- Po powrocie prądu przekaźnik musi pozostać wyłączony. Ustaw to w Home Assistant (zachowanie po włączeniu zasilania: wyłączony).
- Podłączenie 230 V musi spełniać obowiązujące normy (we Francji NF C 15-100). Zleć je elektrykowi, jeśli nie masz uprawnień.

![Przekaźnik włącza i wyłącza grzejnik; zabezpieczeniem pozostaje termostat grzejnika ustawiony na stałą temperaturę](../../custom_components/chauffage_predictif/schemas/pl/securite_electrique.svg)

## 2. Instalacja

W **Ustawienia, Marketplace** dodaj repozytorium z linku: `https://github.com/bf5v448m2b-lang/redoux-ha`. Marketplace może poprosić o połączenie z kontem GitHub. Zainstaluj „Warm Spell (Redoux)”, potem uruchom ponownie Home Assistant, jeśli o to poprosi.

## 3. Pytania kreatora

**Ustawienia, Urządzenia oraz usługi, Dodaj integrację**, „Warm Spell (Redoux)”: 15 minut. Na każdym ekranie możesz się cofnąć bez utraty wpisanych danych.

![Termometry informują integrację, a ona steruje przekaźnikami grzejników](../../custom_components/chauffage_predictif/schemas/pl/principe_electrique.svg)

Niektóre ekrany tylko wyjaśniają: przeczytaj i zatwierdź. Na tych trzeba coś wybrać:

1. „Witamy”: zostaw zaznaczone **Zacznij od obserwacji (zalecane)**.
2. „Twoje oczekiwania”: grzejniki elektryczne. O roletach: [SHUTTERS.md](SHUTTERS.md).
3. „Bezpieczeństwo: przeczytaj, zanim przejdziesz dalej”: przeczytaj, potem zaznacz pole.
4. „Serwis pogodowy”: wybierz prognozę.
5. „Temperatury początkowe”: Komfort, Eko, Nieobecność, Ochrona przed mrozem.
6. „Znalezione pokoje”: odznacz te, które dodasz później.
7. „Pokój 1 z N” i następne: nazwa, termometr, **Przekaźniki grzejników w tym pokoju**, okna.
8. „Twoje strefy ogrzewania”: wybierz **Jedna strefa dla wszystkich pokoi**, jeśli godziny są wszędzie takie same.
9. „Kalendarz wyjątków”: **Utwórz kalendarz „Ogrzewanie” na twoje wyjątki (zalecane)**.
10. „Opcje”: zostaw proponowane wybory. Wszystko zmienisz potem na stronie **Funkcje**.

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

1. Przekaźnik wyłączony: grzejnik pozostaje zimny.
2. Przekaźnik włączony: grzejnik robi się ciepły w ciągu kilku minut.
3. Odłącz zasilanie przekaźnika, a potem je przywróć: przekaźnik musi pozostać wyłączony.
4. Po godzinie grzania dotknij przekaźnika lub gniazdka: mogą być najwyżej letnie. Jeśli są gorące, wyłącz wszystko i użyj mocniejszego przekaźnika.

Próbę grzejników wykonasz potem w Konfiguruj, Próba grzejników. Zaznacz **Jestem blisko grzejników i mogę ich dotknąć**, wybierz grzejniki, zatwierdź. Każdy musi zacząć grzać w ciągu 3 minut, a potem się wyłączyć.

![Próba włącza grzejnik: przekaźnik musi odpowiedzieć w ciągu 3 minut, a potem wraca do poprzedniego stanu](../../custom_components/chauffage_predictif/schemas/pl/essai_radiateurs.svg)

## 7. Włącz rzeczywiste sterowanie

Najpierw zatrzymaj dotychczasowy system ogrzewania.

1. **Konfiguruj**, **Uruchomienie**: próbę i 3 dni integracja sprawdza sama. Pole przekaźników zaznacz tylko wtedy, gdy są zamontowane i wypróbowane.
2. Strona **Ustawienia**: włącz **Rzeczywiste sterowanie**.

![Trzy warunki, zanim włączysz rzeczywiste sterowanie](../../custom_components/chauffage_predictif/schemas/pl/mise_en_service_electrique.svg)

Gotowe, gdy karta „Na jakim etapie jesteś?” pokazuje „Etap 3 z 3: sterowanie”. Aby się wycofać, wyłącz **Rzeczywiste sterowanie**. Odwilż wyłącza wtedy twoje grzejniki i nic więcej nie wysyła: uruchom ponownie dotychczasowe ogrzewanie, inaczej dom nie będzie ogrzewany.

## 8. Gdy coś nie działa

| Objaw | Prawdopodobna przyczyna | Co zrobić |
|---|---|---|
| „Brak pomiaru temperatury” | Słaba bateria termometru | Wymień baterię. |
| W strefie działa ochrona przed mrozem | Tydzień nie został zapisany | **Program**, **Zapisz**. |
| „Grzejnik nie przeszedł próby” | Przekaźnik niedostępny | Powtórz próbę albo potwierdź na ekranie **Uruchomienie**. |
| „Grzejniki zostały wyłączone ze względów bezpieczeństwa” | Integracja jest wyłączona | Włącz ją ponownie w **Ustawienia, Urządzenia oraz usługi**. |

Często wybija bezpiecznik? Przeczytaj o ograniczaniu mocy w [PRESENCE.md](PRESENCE.md).

Dalej: [DAILY_USE.md](DAILY_USE.md).
