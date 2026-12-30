# Otterdated

<img src="assets/icon.png" width="128" height="128" alt="Ein Otter im Wasser mit einem Update-Pfeil">

Ein Decky-Plugin, das in Steam Bescheid gibt, wenn es für Windows-Spiele aus Lutris ein Update oder einen neuen DLC gibt. Es liest nur. Updates installierst du selbst.

> **Testversion.** Bisher vor allem mit erfundenen Spielen getestet. Der Vergleich mit GOG ist noch nie gegen den echten Dienst gelaufen.

## Installieren

1. In den Decky-Einstellungen den **Entwicklermodus** einschalten.
2. Unter **Entwickler** bei **Plugin von URL installieren** diese Adresse eingeben. Sie führt immer zur neuesten Testversion:

   ```
   github.com/akrueger90/lutris-update-checker/releases/download/test/Otterdated.zip
   ```

Vorher hieß das Plugin „Lutris Update Checker“. Beim ersten Start übernimmt Otterdated dessen Einstellungen.

Aktualisieren: ganz unten im Plugin auf **Plugin aktualisieren** drücken.

## So funktioniert es

- Einmal am Tag, oder mit **Jetzt prüfen**, sucht das Plugin jedes Windows-Spiel aus Lutris auf Steam.
- Steam nennt keine Versionsnummer, nur eine Build-Nummer und ein Datum. Sind alle Spieldateien älter als der Build auf Steam, meldet das Plugin ein Update. Dasselbe gilt, wenn ein neuer Build erscheint, während die Dateien gleich bleiben.
- Sind die Dateien neuer, das Programm selbst aber viel älter, steht das Spiel unter **Vielleicht veraltet**, ohne Benachrichtigung.
- **Ich habe die neueste Version** merkt sich den aktuellen Build. Gemeldet wird dann erst der nächste.
- Neue DLCs werden ab der zweiten Prüfung gemeldet, angekündigte erst, wenn sie erschienen sind. Welche du schon hast, ist über Steam nicht erkennbar.
- Klappt die Prüfung bei einzelnen Spielen nicht, steht der Grund beim Spiel, und das Plugin versucht es später noch einmal.
- GOG-Spiele mit `goggame-*.info` werden direkt mit GOG verglichen.
- Findet das Plugin ein Spiel nicht eindeutig, wählst du es selbst aus. Dafür kannst du nach einem anderen Titel oder der Steam-Nummer suchen. Spiele, für die der Vergleich nicht passt, etwa alte DVD-Fassungen, lassen sich mit **Dieses Spiel nicht prüfen** abschalten.

Dafür gehen die Namen und Steam-Nummern der Spiele an Steam, GOG und den inoffiziellen Dienst [api.steamcmd.net](https://www.steamcmd.net).
