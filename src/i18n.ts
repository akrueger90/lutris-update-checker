// The plugin follows Steam's language. English texts are the keys.
const german: Record<string, string> = {
  "News for {n} games": "Neues bei {n} Spielen",
  "New DLC": "Neuer DLC",
  "Update available": "Update verfügbar",
  "Maybe outdated": "Vielleicht veraltet",
  "Not assigned": "Nicht zugeordnet",
  "Up to date": "Aktuell",
  "Not checked": "Wird nicht geprüft",
  "Not checked yet": "Noch nicht geprüft",
  "Not found on Steam. Choose the game yourself.": "Auf Steam nicht eindeutig gefunden. Wähle das Spiel selbst aus.",
  "Installed": "Installiert",
  "files from": "Dateien vom",
  "build from": "Stand vom",
  "The program is much older than the build on Steam. Better have a look.": "Das Programm ist viel älter als der Stand auf Steam. Schau lieber nach.",
  "DLCs not installed": "Nicht installierte DLCs",
  "DLCs on Steam": "DLCs auf Steam",
  "Latest patch notes": "Letzte Patchnotes",
  "Test version": "Testversion",
  "This is the newest test version.": "Das ist die neueste Testversion.",
  "Could not update": "Aktualisieren nicht möglich",
  "Update plugin": "Plugin aktualisieren",
  "Close": "Schließen",
  "I have the newest version": "Ich habe die neueste Version",
  "Game on Steam": "Spiel auf Steam",
  "Check this game again": "Dieses Spiel wieder prüfen",
  "Don't check this game": "Dieses Spiel nicht prüfen",
  "Not all games could be checked": "Nicht alle Spiele konnten geprüft werden",
  "Last check": "Letzte Prüfung",
  "Checking…": "Prüfe …",
  "Try again": "Erneut versuchen",
  "Loading games…": "Lade Spiele …",
  "The game list can't be loaded": "Die Spieleliste lässt sich nicht laden",
  "Decky didn't start the plugin's background service, or it has crashed. Restart the device once.": "Decky hat den Hintergrunddienst des Plugins nicht gestartet, oder er ist abgestürzt. Starte das Gerät einmal neu.",
  "With many games this takes a few minutes.": "Bei vielen Spielen dauert das einige Minuten.",
  "No Windows games found in Lutris.": "Keine Windows-Spiele in Lutris gefunden.",
  "Check now": "Jetzt prüfen",
};

export function t(text: string): string {
  const steam = (window as unknown as { LocalizationManager?: { m_rgLocalesToUse?: string[] } }).LocalizationManager;
  const locale = steam?.m_rgLocalesToUse?.[0] ?? navigator.language;
  return locale.toLowerCase().startsWith("de") ? german[text] ?? text : text;
}
