# Obecność, tymczasowy Komfort i ograniczanie mocy

## Tymczasowy Komfort

Strona **Start**, karta „Tymczasowy Komfort”: przełącznik dla każdej strefy. Włącza w strefie Komfort na wybrany **Czas trwania**, nawet podczas nieobecności. Wyłącz go, aby wrócić do programu.

Jeśli zaplanowany Komfort zaczyna się mniej niż godzinę później, strefa pozostaje w Komforcie także w przerwie.

Przy ogrzewaniu podłogowym proponowany czas to 4 godziny: ciepło dociera dopiero po kilku godzinach. Przy innych rodzajach ogrzewania to 2 godziny.

W twoich kalendarzach nic nie jest zapisywane.

## Obecność

Funkcja opcjonalna. Gdy ktoś jest w domu poza godzinami Komfort, jego strefa przechodzi na Komfort:

- **rano** do 14:00;
- **po południu** do wieczornego Komfortu, bez przerwy pomiędzy. Jeśli na wieczór nie zaplanowano Komfortu, do 22:00.

Obecność wykryta między 13:00 a 14:00 liczy się na popołudnie: godzina grzania nic by nie dała. Jeśli ktoś był w domu już rano, o dalszym ciągu decyduje to, co dzieje się po 14:00. Tę godzinę, na początku 14:00, zmienisz ustawieniem **Początek popołudnia** w **Konfiguruj**, **Obecność**.

### Co świadczy o obecności

- **Roleta poruszona na miejscu.** Rolety przypisane do okien są śledzone od razu, bez ustawiania.
- **Inne urządzenie obsłużone na miejscu**, jeśli je dodasz: przełącznik, światło, przycisk, czujnik otwarcia.
- **Czujnik obecności**, aktywny przez 5 minut albo dwa razy w ciągu pół godziny. Krótkie przejście się nie liczy.

Każde urządzenie dotyczy strefy swojego pokoju. Jeśli nie jest przypisane do okna, umieść je we właściwym obszarze Home Assistant.

### Co się nie liczy

- Polecenie wydane przez Home Assistant: ekran, aplikacja Home Assistant, asystent głosowy, automatyzacja, scena, inna integracja. Osoba, która je wydała, może być gdzie indziej.
- Urządzenie, które działa prawie codziennie o tej samej minucie. To zegar.
- To, co dzieje się w nocy, po wieczornym Komforcie, w ciągu pół godziny po okresie Komfort (wychodzisz z domu) i w ciągu godziny przed nim (dom już się nagrzewa).
- To, co dzieje się podczas zaplanowanej nieobecności, chyba że zaznaczysz **Wykrywaj także podczas zaplanowanej nieobecności**.
- Pusty dom, jeśli wskażesz **Osoby w domu**: zwykły program wraca kwadrans po wyjściu ostatniej osoby.

Wyłączenie tymczasowego Komfortu w strefie zatrzymuje też wykrywanie obecności, do następnej połowy dnia.

### Ograniczenia

Roleta otwarta tuż przed wyjściem, ponad pół godziny po końcu Komfortu, niepotrzebnie grzeje strefę do 14:00. Zwiększ ustawienie **Przerwa po okresie Komfort** albo wskaż osoby w domu.

Polecenie z aplikacji producenta rolety albo z jej własnego harmonogramu nie przechodzi przez Home Assistant. Odwilż uznaje je za ruch na miejscu. Lepiej steruj tymi roletami z Home Assistant. Timer wbudowany w roletę przez pierwsze trzy dni jest brany za człowieka.

> **Grzejniki elektryczne**
>
> ## Ograniczanie mocy
>
> Gdy dom przekracza wybraną moc, Odwilż wstrzymuje niektóre grzejniki, zaczynając od najmniej zimnych pokoi. Potem włącza je po kolei, najwcześniej po 3 minutach. Jeśli dom długo pobiera dużo prądu, pokoje są ogrzewane na zmianę.
>
> Potrzebny jest licznik, który podaje moc całego domu do Home Assistant, co najmniej raz na minutę. Wybierz go w **Konfiguruj**, **Ograniczanie mocy**, z limitem trochę niższym niż twoja moc umowna.
>
> Jeśli licznik nie odpowiada przez 10 minut, ograniczanie mocy się wyłącza i informuje o tym alert. Jedynym zabezpieczeniem twojej instalacji pozostaje bezpiecznik. W symulacji ograniczanie mocy nie dotyka żadnego grzejnika.

Te funkcje testowano w symulacji. Przez pierwsze dni śledź ich dziennik.
