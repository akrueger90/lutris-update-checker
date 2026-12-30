# Lutris Update Checker

Ein Decky-Plugin, das in Steam Bescheid gibt, wenn es für Windows-Spiele aus Lutris ein Update oder einen neuen DLC gibt. Es liest nur. Updates installierst du selbst.

> **Testversion.** Die automatischen Tests laufen mit erfundenen Spielen. Auf einem echten Gerät ist sie noch nicht erprobt.

## Installieren

1. In den Decky-Einstellungen den **Entwicklermodus** einschalten.
2. Unter **Entwickler** bei **Plugin von URL installieren** diese Adresse eingeben. Sie führt immer zur neuesten Testversion:

   ```
   github.com/akrueger90/lutris-update-checker/releases/download/test/LutrisUpdateChecker.zip
   ```

Aktualisieren: ganz unten im Plugin auf **Plugin aktualisieren** drücken.

## So funktioniert es

- Einmal am Tag, oder mit **Jetzt prüfen**, sucht das Plugin jedes Windows-Spiel aus Lutris auf Steam.
- Steam nennt keine Versionsnummer, nur eine Build-Nummer und ein Datum. Sind alle Spieldateien älter als der Build auf Steam, meldet das Plugin ein Update.
- Sind die Dateien neuer, das Programm selbst aber viel älter, steht das Spiel unter **Vielleicht veraltet**, ohne Benachrichtigung.
- **Ich habe die neueste Version** merkt sich den aktuellen Build. Gemeldet wird dann erst der nächste.
- Neue DLCs werden ab der zweiten Prüfung gemeldet. Welche du schon hast, ist über Steam nicht erkennbar.
- GOG-Spiele mit `goggame-*.info` werden direkt mit GOG verglichen.
- Findet das Plugin ein Spiel nicht eindeutig, wählst du es selbst aus. Spiele, für die der Vergleich nicht passt, etwa alte DVD-Fassungen, lassen sich mit **Dieses Spiel nicht prüfen** abschalten.

Dafür gehen die Namen und Steam-Nummern der Spiele an Steam, GOG und den inoffiziellen Dienst [api.steamcmd.net](https://www.steamcmd.net).
