# Sprzęt do ogrzewania wodnego

Nie narzucamy żadnej marki: liczą się funkcje. O grzejnikach elektrycznych przeczytasz w [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## Co jest potrzebne

Home Assistant 2026.12 lub nowszy, z bramką Zigbee: **ZHA** lub **Zigbee2MQTT**. Urządzenia muszą już być dodane i przypisane do swoich obszarów (pokoi).

### W każdym przypadku

- **Home Assistant** z donglem Zigbee (na przykład SONOFF ZBDongle-E).
- **Termometr w każdym pokoju**, na wysokości około 1,5 m, z dala od bezpośredniego słońca, okien i ogrzewania.
- **Baterie**: wybieraj, o ile to możliwe, urządzenia na baterie AA lub AAA.
- Przykłady na baterie AAA: SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- Można w nich użyć akumulatorków NiMH. Baterii guzikowych (CR2032, CR2450, CR2477) nie da się ładować. Przy akumulatorkach niektóre urządzenia zgłaszają słabą baterię zbyt wcześnie: opcja Monitorowanie baterii o tym wie i to uwzględnia.

### Ogrzewanie wodne

- **Głowica termostatyczna Zigbee na każdy grzejnik wodny lub każdą pętlę ogrzewania podłogowego.**
- **Przekaźnik do kotła**, podłączony zamiast termostatu pokojowego.
- Ogrzewanie podłogowe: ograniczenie temperatury zasilania (do około 35 °C) i termostat bezpieczeństwa podłogówki.
- Przykład głowicy: SONOFF TRVZB (3 baterie AA).
- Jeśli wejście termostatu w twoim kotle wymaga styku bezpotencjałowego (bez napięcia, najczęstszy przypadek): SONOFF MINI-ZBD (styk bezpotencjałowy, 12 do 48 V, 1 A).
- Jeśli jest to 230 V: SONOFF ZBMINIR2 (10 A, z przewodem neutralnym).
- Znajdziesz to w instrukcji kotła. W razie wątpliwości zapytaj instalatora: przekaźnik 230 V podłączony do wejścia niskonapięciowego niszczy płytę kotła.

### Monitorowanie gazu

- **Inteligentny licznik gazu Gazpar** od GRDF, francuskiego operatora sieci gazowej.
- **Integracja „GrDF Gazpar”**, którą zainstalujesz z Marketplace Home Assistant, z twoim kontem GRDF.
- Odczyty pojawiają się 2 do 3 dni po zużyciu: ostatnie dni pojawiają się później.
- Podaj cenę kWh w Konfiguruj, Opcje i powiadomienia. Kwoty są bez abonamentu.
- Bez tego monitorowania ogrzewanie działa tak samo.

## Inne elementy

- **Termometr**: co najmniej jeden pomiar na kwadrans, z dokładnością do 0,1 °C lub lepszą. Czujnik obecności słabo się do tego nadaje: rzadko mierzy, a bateria szybko się wyczerpuje.
- **Serwis pogodowy**: integracja z prognozą godzinową, na przykład Météo-France. Bez termometru zewnętrznego to z niej pochodzi temperatura na zewnątrz.
- **Termometr zewnętrzny** (opcjonalnie): najbardziej przydatny dodatek. Umieść go w cieniu, nie przy metalu, nie w zamkniętym woreczku i nie za roletą. Zamknięta roleta zakłóca łączność radiową: jeśli sygnał słabnie w nocy, winna jest roleta, a nie zimno. Źle umieszczony termometr jest gorszy niż jego brak.
- **Akumulatorki**: monitorowanie baterii uczy się, na ile naprawdę wystarczają. Akumulatorek rozpoznaje po napięciu.
- **Przekaźnik z wewnętrznym timerem** (opcjonalnie, ZHA): przekaźnik wyłącza się sam, jeśli Home Assistant się zatrzyma. Potrzebne jest nowe oprogramowanie (firmware). Zbyt stary przekaźnik nie przyjmuje timera: informuje o tym alert i proponuje wyłączenie tej funkcji. Zigbee2MQTT nie steruje tym timerem.

## Pułapki

- **Głowice, które same się zamykają.** Głowica zamontowana przy gorącym grzejniku może uznać, że pokój jest już ciepły. Ten błąd usuwa korekta temperatury ustawiona w głowicy (na przykład −6 °C). Próba głowic sprawdza, czy głowica otwiera się w ciągu 3 minut. Potem obserwuj ją przez 30 minut: głowica nie może sama się zamknąć, gdy grzejnik jest gorący.
- **Ujemna korekta i zimny dom.** Przy −6 °C głowica, która mierzy 11 °C, uznaje, że jest 5 °C: temperatura zadana 5 °C, która miała ją zamknąć, już jej nie zamyka. W pustym domu, przy około 11 do 12 °C, pokoi nie da się już regulować osobno. Zostaw wyższą temperaturę Nieobecność albo mniejszą korektę, a próbę rób w ogrzanym domu.
- **Głowice całkiem otwarte lub całkiem zamknięte.** Kreator proponuje temperaturę otwarcia 30 °C i zamknięcia 5 °C. Temperatura mierzona przez głowicę jest pomijana: zafałszowuje ją rura.
- **Podłogówka: ograniczone zasilanie.** Ogranicz temperaturę wody zasilającej do około 35 °C, na kotle lub zaworem mieszającym. Inaczej wylewka może się uszkodzić. Przedtem nie włączaj rzeczywistego sterowania. Zachowaj termostat bezpieczeństwa podłogówki, połączony szeregowo z przekaźnikiem: przekaźnik go nie zastępuje. Nowa podłogówka musi najpierw wyschnąć na samym kotle, bez sterowania, według zaleceń producenta.
- **Grzejniki.** Na początku nie trzeba niczego specjalnie ustawiać.
- **Przekaźnik kotła.** Zastępuje termostat pokojowy. Wewnętrzne zabezpieczenia kotła pozostają na miejscu i muszą działać bez Home Assistant. Po przerwie w zasilaniu sprawdź, czy przekaźnik pozostał wyłączony.
- **Pompa obiegowa.** Zużywa się, gdy pracuje przy wszystkich zamkniętych zaworach. Zaplanuj by-pass lub grzejnik bez głowicy.
- **Sieć Zigbee.** Dodaj co najmniej jedno urządzenie zasilane z sieci, które przekazuje sygnał Zigbee, na przykład gniazdko. Jeśli jedynym takim urządzeniem jest przekaźnik kotła, to po jego awarii milkną czujniki, które łączą się przez niego. Czujniki sygnału w ZHA są domyślnie wyłączone. Ich włączenie przeładowuje ZHA (około 1 minuty) i pomaga rozmieścić urządzenia.
- **Baterie.** Przy słabej baterii termometr działa nieregularnie. Monitorowanie baterii zalecamy dla głowic i termometrów.

## Głowice, które regulują same, i kocioł, który działa sam

Dwa wybory w kreatorze, oba opcjonalne.

- **Głowice z temperaturą zadaną.** Głowica sama reguluje swoje otwarcie. Musi zgłaszać, czy grzeje. Czujnik zewnętrzny jest opcjonalny: jeśli głowica go obsługuje, integracja wysyła do niej temperaturę pokoju. Bez niego integracja uczy się różnicy między głowicą a pokojem i ją wyrównuje. Przy ogrzewaniu podłogowym to niezalecane: wylewka reaguje zbyt wolno dla takiej głowicy.
- **Kocioł, który działa sam.** Integracja steruje tylko głowicami. Bez czujnika pracy nie wie, czy kocioł grzał: uczenie się może się mylić, a godziny pracy na gazie są szacowane. Wystarczy czujnik, który masz już w Home Assistant. Kocioł może pompować przy zamkniętych głowicach: zaplanuj by-pass.
