# Projektanweisungen

Der lokale WordPress-MCP-Server benötigt Python 3.11 oder neuer. Installiere die Projektabhängigkeiten mit `python -m pip install -r requirements.txt`.

- Führe `python -m unittest discover -s tests -v` und `python -m compileall -q install.py server tests` aus.
- Führe `ruff check --select F63,F7,F82 install.py server tests` aus. Diese Regeln prüfen Syntaxprobleme und undefinierte Namen.
- Simuliere WordPress-REST-Aufrufe in Tests. Verwende keine produktiven Zugangsdaten oder Website-Inhalte.
- Bewahre die feste HTTPS-Zieladresse, die REST-Routenbegrenzung und die Prüfungen für Schreibzugriffe. Änderungen an bestehenden Seiten benötigen weiterhin den vorgesehenen Bestätigungs- und Sicherungsablauf.
- Halte das WordPress-Anwendungspasswort im Betriebssystem-Schlüsselspeicher. Lokale Konfiguration und Sicherungen gehören nicht ins Repository.
