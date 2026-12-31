# WordPress Editor MCP

**Version 0.4.0** · Python 3.11+ · STDIO · [MIT](LICENSE)

Ein lokaler MCP-Server mit 16 Werkzeugen für die redaktionelle Arbeit an einer WordPress-Website. Die Website wird bei der Einrichtung festgelegt. Alle Schreibrechte sind zunächst ausgeschaltet. Bestehende veröffentlichte Seiten lassen sich nach Prüfung eines konkreten Änderungsvorschlags aktualisieren.

## Voraussetzungen

- WordPress mit erreichbarer REST-API unter `https://example.org/wp-json/wp/v2/` und Unterstützung für [Anwendungspasswörter](https://developer.wordpress.org/rest-api/using-the-rest-api/authentication/). Die Beispieladresse durch die eigene kanonische Domain ersetzen. Nur HTTPS am Domainstamm, Standardport 443, keine URL-Pfade oder Weiterleitungen. Internationalisierte Domains in ASCII-Schreibweise angeben.
- Eigenes WordPress-Konto mit möglichst wenigen Rechten. Für eigene Beitragsentwürfe genügt in der Regel die Rolle Mitarbeiter. Für Seitenbearbeitung einen Redakteur einsetzen. Administratoren sind für Schreibzugriffe gesperrt.
- Linux mit entsperrtem Secret Service, macOS mit Schlüsselbund oder Windows mit Anmeldeinformationsverwaltung. Setup und MCP im selben Benutzerkonto starten.
- Einen MCP-Client mit lokalem STDIO-Transport. Der Client kann Inhalte an einen KI-Anbieter übertragen. Vertrauliche Daten vorab prüfen.

## Installation aus dem Quellcode

Das Quellarchiv entpacken oder das Repository klonen. Im Projektordner eine eigene virtuelle Umgebung anlegen. Ein aktives WordPress-Backup vor der ersten Änderung prüfen.

### Linux und macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server/setup.py --check-keyring
.venv/bin/python server/setup.py
.venv/bin/python server/setup.py --check
.venv/bin/python install.py --codex-config
```

Unter Debian/Ubuntu bei Bedarf zuerst `python3-venv` und `gnome-keyring` installieren. Die grafische Sitzung und der Schlüsselbund müssen aktiv sein. Die Einrichtung ohne sudo starten.

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server\setup.py --check-keyring
.\.venv\Scripts\python.exe server\setup.py
.\.venv\Scripts\python.exe server\setup.py --check
.\.venv\Scripts\python.exe install.py --codex-config
```

Bei einer anderen unterstützten Python-Version die Versionsnummer in der ersten Zeile anpassen.

### Domain und Zugangsdaten einrichten

1. Im WordPress-Benutzerprofil für den vorgesehenen Benutzer ein eigenes Anwendungspasswort erzeugen.
2. Beim ersten Setup die kanonische Adresse eingeben und das angezeigte Ziel genau prüfen. Erst nach Bestätigung liest das Setup die Zugangsdaten ein und prüft die Anmeldung. Das Anwendungspasswort nur in der verdeckten Eingabe eingeben.
3. Für einen ersten Lesetest alle fünf Schreibfragen mit **n** beantworten. Das Passwort liegt im Betriebssystem-Schlüsselbund. Domain, Kontoname und Schalter stehen lokal in `~/.wordpress-editor-mcp/config.json`. Unter Windows steht `~` für das Benutzerprofil.
4. Der letzte Installationsbefehl gibt einen TOML-Abschnitt für Codex aus. Diesen in die eigene `~/.codex/config.toml` übernehmen. Keine fremden Einträge überschreiben. Andere STDIO-Clients verwenden denselben absoluten Python-Pfad als Befehl und den absoluten Pfad zu `server/server.py` als einziges Argument. Unter Linux die Sitzungsvariablen DBUS_SESSION_BUS_ADDRESS und XDG_RUNTIME_DIR an den Prozess weitergeben.
5. Client vollständig neu starten. Mit `wp_status` die Zieladresse, Rolle und Schalter prüfen. Dann beispielsweise „Liste mit wp_list_content die veröffentlichten Seiten auf. Ändere nichts.“ testen.

Eine direkte STDIO-Konfiguration genügt. Der optionale lokale Marketplace-Installer `python install.py` ist für kompatible Clients vorgesehen. Er kopiert den Server, benötigt aber weiterhin die ursprüngliche virtuelle Umgebung. Nicht beide Registrierungen gleichzeitig verwenden.

## Betrieb und Wechsel von älteren Versionen

Für die folgenden Befehle den Python-Interpreter der virtuellen Umgebung verwenden.

| Befehl | Wirkung |
|---|---|
| `python server/setup.py --check-keyring` | Lokalen Schlüsselspeicher ohne WordPress-Zugriff prüfen |
| `python server/setup.py --check` | WordPress-Anmeldung und Rechte lesen |
| `python server/setup.py --configure-tools` | Seitenentwürfe, Papierkorb und Bilduploads einzeln schalten |
| `python server/setup.py --disable-writes` | Alle fünf Schreibrechte lokal abschalten |
| `python server/setup.py` | Konto, Passwort und alle Schreibrechte für das bereits festgelegte Ziel einrichten |

Version 0.4.0 verwendet einen eigenen Profilordner und einen nach Domain getrennten Schlüsselbundeintrag. Bei einem Wechsel von 0.3.x das neue Projekt separat installieren und ein neues Anwendungspasswort für das geprüfte Ziel einrichten. Alte Profile, Schlüsselbundeinträge und Sicherungen bleiben erhalten. Sie werden nicht automatisch übernommen. Im Client jeweils nur die gewünschte Installation aktivieren. Vor einem Wechsel der Website den MCP stoppen, das bisherige Profil sicher archivieren und mit einem leeren Profil neu einrichten. Bestehende Freigabepläne verfallen beim Neustart.

## Die 16 Werkzeuge

| Werkzeuge | Funktion |
|---|---|
| `wp_status` | Domain, Benutzer, Rolle und Schreibrechte prüfen |
| `wp_list_content`, `wp_get_content` | Veröffentlichte Beiträge und Seiten lesen. Listen mit page und limit von 1 bis 30 Einträgen pro Seite abrufen |
| `wp_list_my_drafts`, `wp_get_my_draft` | Eigene Beitragsentwürfe lesen |
| `wp_create_draft`, `wp_update_draft` | Eigene Beitragsentwürfe nach ausdrücklicher Freigabe direkt schreiben |
| `wp_get_page_source` | Rohinhalt einer veröffentlichten Seite lesen |
| `wp_prepare_page_update`, `wp_apply_page_update` | Eindeutigen Textausschnitt ersetzen. Der zweite Aufruf ändert die öffentliche Seite sofort |
| `wp_list_page_drafts` | Eigene Seitenentwürfe auflisten oder mit page_id einen eigenen Entwurf samt Rohinhalt lesen |
| `wp_create_page_draft`, `wp_update_page_draft` | Neuen Seitenentwurf erstellen oder Titel und Inhalt eines eigenen Entwurfs ersetzen |
| `wp_trash_content`, `wp_restore_content` | Eigene Beiträge oder Seiten in den Papierkorb verschieben und als Entwurf zurückholen |
| `wp_upload_media` | Einzelbild aus dem lokalen Upload-Ordner in die Mediathek laden |

### Änderungen freigeben

Vor jeder Änderung ausdrückliche Zustimmung einholen. Die beiden direkten Beitragswerkzeuge schreiben sofort. Für veröffentlichte Seiten zuerst den Rohinhalt lesen, mit `wp_prepare_page_update` einen Plan erzeugen und erst nach Freigabe des vollständigen Diffs `wp_apply_page_update` aufrufen. Bei Gutenberg, Shortcodes und Seitenbuildern die Struktur erhalten. In Metadaten gespeicherte Layouts können nicht zuverlässig über den Seiteninhalt bearbeitet werden.

Für Seitenentwürfe, Papierkorb, Wiederherstellung und Medien dasselbe Werkzeug zweimal aufrufen. Beispiel für eine neue Seite:

1. `wp_create_page_draft` mit `{"title":"Test","content_html":"<p>Entwurf</p>"}` liefert einen Vorschlag ohne WordPress-Änderung.
2. Ziel und vollständige Änderungen zeigen. Ausdrückliche Freigabe abwarten.
3. `wp_create_page_draft` mit `{"plan_id":"<zurückgegebene ID>"}` anwenden. Bei Änderungen bestehender Objekte dieselben Zielparameter erneut übergeben.
4. Ergebnis prüfen. Bei `verified_exact: false` oder Netzwerkfehler den aktuellen Zustand erneut lesen, bevor weitere Änderungen erfolgen.

Die Pläne gelten 30 Minuten im selben Prozess. Vor dem Ändern bestehender Seiten und vor Papierkorboperationen wird das Original im Profil unter `backups/` gesichert. Eine parallele Änderung zwischen Prüfung und Schreiben bleibt möglich.

### Papierkorb und Dateien

Papierkorb und Wiederherstellung erfordern zusätzlich die Schreibfreigabe für Entwürfe des jeweiligen Typs. Für veröffentlichte Seiten greift zusätzlich die Seitenprüfung. Bei veröffentlichten Inhalten muss `expected_status` ausdrücklich `publish` sein. Das kann bestehende Links unterbrechen. Der Server bietet kein endgültiges Löschen an. WordPress kann den Papierkorb automatisch leeren.

Die Wiederherstellung führt immer zu einem Entwurf. Die ursprüngliche Titelform wird aus der zum Papierkorbstand passenden lokalen Zuordnung übernommen. Ohne passende Zuordnung wird das Entfernen eines abschließenden `__trashed` oder `__trashed-<Zahl>` vorgeschlagen. Diesen Vorschlag vor der Freigabe besonders prüfen.

Für einen Upload die freigegebene Datei unter `~/.wordpress-editor-mcp/uploads/` ablegen. Nur den Dateinamen übergeben, z. B. `logo.png`. Erlaubt sind ASCII-Buchstaben, Ziffern, Bindestrich, Unterstrich und die Endungen .jpg, .jpeg, .png oder .webp. Grenzen sind 8 MiB vor und nach der Verarbeitung sowie 24 Megapixel. Bilder werden neu kodiert und Metadaten entfernt. JPEG und WebP können dabei Qualität verlieren. **Medien können auch bei unveröffentlichten Seiten öffentlich abrufbar sein.**

## Entwicklung

```bash
python -m pip install -r requirements.txt ruff
python -m unittest discover -s tests -v
python -m compileall -q install.py server tests
ruff check --select F63,F7,F82 install.py server tests
```

Nur simulierte REST-Antworten und fiktive Zugangsdaten in Tests verwenden. Siehe [Sicherheitsmodell und Meldeweg](SECURITY.md), [Änderungen](CHANGELOG.md) und [MIT-Lizenz](LICENSE).
