# Rolety

Integracja odczytuje położenie twoich rolet. Jeśli tego chcesz, steruje nimi: otwieranie rano, zamykanie wieczorem, ochrona przed upałem.

![Okres gorący: roleta zamyka się przed słońcem, a potem otwiera. Okres zimny: słońce wpada](../../custom_components/chauffage_predictif/schemas/pl/volets.svg)

## Czego potrzebujesz

- **Twoje rolety muszą być widoczne w Home Assistant jako encje typu „Roleta”**, które możesz otwierać i zamykać z Home Assistant.
- **Muszą podawać swoje położenie.**
- Bez położenia integracja nie widzi, kiedy ruszasz roletą ręcznie, i nie może uszanować twojego wyboru.
- Somfy: centrala TaHoma, integracja Overkiz w Home Assistant. Silniki io-homecontrol podają swoje położenie. Silniki RTS go nie podają.
- Bubendorff lub Legrand: centrala iDiamant with Netatmo, integracja Netatmo w Home Assistant.
- Rolety przewodowe: sterownik rolet Zigbee zamontowany za przyciskiem ściennym.

## Pierwsze kroki

1. Na ekranie każdego pokoju wskaż roletę każdego okna. Na stronie integracji użyj **Skonfiguruj ponownie** przy pokoju.
2. Otwórz **Konfiguruj**, **Rolety**. Zaznacz **Steruj roletami** i wybierz rolety. Pozostałych integracja nie rusza.
3. Przez kilka dni pozwól integracji zapisywać, co by zrobiła. Dziennik czujnika „Rolety” pokazuje 40 ostatnich decyzji. Przykład: „Zamknięcie w symulacji (Okno w salonie): słońce na szybie”.
4. Jeśli decyzje ci odpowiadają, włącz **Rzeczywiste sterowanie roletami** (strona **Rolety**), na początku wyłączone.

Polecenia są wysyłane tylko wtedy, gdy pole jest zaznaczone, przełącznik włączony, obserwacja zakończona i żaden inny system nie steruje twoimi roletami. Ogrzewanie może pozostać w symulacji.

## Ochrona przed słońcem

W okresie **Automatycznie** integracja przewiduje temperaturę każdego pokoju na dwa dni, przy otwartych roletach.

- Pozostaje poniżej limitu: słońce wpada.
- Miałaby przekroczyć limit: potrzebne rolety zamykają się, zanim nadejdzie słońce, i otwierają się, gdy odejdzie.
- Na zewnątrz średnio poniżej 12 °C przez te dwa dni: żadna roleta nie zamyka się z powodu słońca.

Limit to ustawienie „Temperatura maksymalna”. Podnieś go, jeśli w pokoju jest za ciemno. Trzy wyjątki:

- Bez słońca pokój wymagałby ogrzewania: limit rośnie do 25 °C.
- Zapowiadany jest upał: limit spada o jeden stopień.
- Odwilż chłodzi pokoje ([pompa ciepła](GUIDE_HEAT_PUMP.md)): limit pozostaje 1 °C poniżej Komfortu klimatyzacji.

Strona **Rolety** pokazuje **Okres gorący**, jeśli zaplanowano ochronę, a w przeciwnym razie **Okres zimny**, i podaje powód. Przykład: „Salon: przy słońcu byłoby 26,4 °C, a limit to 25 °C”.

Możesz też narzucić okres:

- **Zawsze gorący**: nasłonecznione rolety się zamykają.
- **Zawsze zimny**: żadna roleta nie zamyka się z powodu słońca.

Prognoza korzysta z tego, czego integracja nauczyła się o każdym pokoju, a jeśli jeszcze nic nie wie, z oszacowania na podstawie szyb. Nigdy nie liczy na wietrzenie. Bez prognozy godzinowej liczą się tylko upały.

Odwilż mówi też, kiedy otworzyć i zamknąć okna: zobacz [Otwieraj okna w dobrym momencie](DAILY_USE.md#otwieraj-okna-w-dobrym-momencie). Nie instaluj dodatkowo integracji „Chłodek”: robi to samo, ale dla domów, których Odwilż nie ogrzewa.

## Ustawienia

Na stronie **Rolety** albo w **Konfiguruj**, **Rolety**: wartości są te same.

- **Otwieranie rolet w pokojach dziennych** i **Otwieranie rolet w sypialniach**: najwcześniejsza godzina otwarcia, na początku 07:30 i 09:00. Roleta nigdy nie otwiera się przed wschodem słońca.
- „Zamykanie wieczorem: minuty przed zachodem słońca”: na początku 30.
- „Temperatura maksymalna”: letni limit dla każdego pokoju, na początku 20 °C i zawsze co najmniej Komfort + 2 °C.
- **Czujnik obecności** (opcjonalnie): rolety zamykają się wieczorem tylko wtedy, gdy przez cały dzień nikogo nie wykrył.

## Funkcje, jedna po drugiej

Każda funkcja ma przełącznik na karcie „Funkcje rolet”. Działają tylko wtedy, gdy zaznaczone jest **Steruj roletami**.

| Funkcja | Co robi | Na początku |
|---|---|---|
| Poranne otwieranie rolet | Otwiera po wschodzie słońca, nigdy przed ustawioną godziną | włączona |
| Wieczorne zamykanie rolet | Zamyka przed zachodem słońca, jeśli przez cały dzień nikogo nie było | włączona |
| Ochrona przed słońcem | Zamyka, zanim nadejdzie słońce, jeśli w pokoju byłoby za gorąco, a potem otwiera | włączona |
| Nie cofaj ręcznych ruchów rolet | Po twoim ruchu zostawia roletę w spokoju na 2 godziny | włączona |
| Tryb nieobecności | Gdy strefa jest w trybie Nieobecność, niezaznaczone rolety są cały czas zamknięte | włączona |
| Czujnik obecności | Wieczorem nie zamyka rolet, jeśli w ciągu dnia ktoś był | włączona |
| Otwieraj wszystkie rolety | Opis poniżej | wyłączona |
| Zamykaj ostatnią roletę | Opis poniżej | wyłączona |

Wyłączenie funkcji **Ochrona przed słońcem** otwiera rolety, które integracja zamknęła z powodu słońca.

## Dwa sposoby otwierania, dwa sposoby zamykania

„Poranne otwieranie rolet” działa samo, o ustawionej godzinie. „Otwieraj wszystkie rolety” czeka na twój ruch: rano, gdy otworzysz ręcznie jedną roletę, otwierają się też pozostałe. Rolety w sypialniach się nie ruszają, chyba że je wybierzesz.

Podobnie „Wieczorne zamykanie rolet” działa samo. „Zamykaj ostatnią roletę” czeka, aż wszystkie inne będą zamknięte, i zamyka ostatnią.

Rolety, dni i godziny wybierasz w **Konfiguruj**, **Rolety**: do 4 reguł otwierania i jedna reguła zamykania. Uruchamia je tylko ruch wykonany przez człowieka, nigdy polecenie integracji.

## Nieobecność

Gdy strefa jest w trybie Nieobecność, sterowane rolety pozostają zamknięte. Tylko te zaznaczone w **Otwarte także podczas nieobecności** nadal się otwierają i zamykają. Roleta, którą otworzysz ręcznie, pozostaje otwarta 2 godziny, a potem się zamyka.

## Zabezpieczenia

- Roleta rusza się najwyżej 12 razy dziennie, z przerwą co najmniej 20 minut między ruchami.
- Roleta otwiera się lub zamyka do końca. Pomiń markizy i żaluzje fasadowe: są wrażliwe na wiatr.
- Jeśli inny system już steruje twoimi roletami, **Rzeczywiste sterowanie roletami** nie da się włączyć.
- Alert wskazuje automatyzacje, które też sterują tą samą roletą. Integracja nigdy ich nie zmienia. Aby ignorowały ruchy integracji, sprawdzaj w nich stan „Roleta w ruchu”.
