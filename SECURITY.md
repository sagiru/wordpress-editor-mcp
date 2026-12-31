# Sicherheit

## Vertrauliche Meldung

Bitte keine Schwachstellendetails, Zugangsdaten, personenbezogenen Inhalte oder Backups in öffentlichen Issues oder Pull Requests veröffentlichen.

Nutze auf GitHub im Reiter **Security** die Funktion **Report a vulnerability**, sobald sie im jeweiligen Repository verfügbar ist. Falls sie fehlt, bitte die Projektleitung über einen bereits bekannten privaten Kontakt um einen vertraulichen Meldeweg. Falls kein Kontakt bekannt ist, frage in einem Issue ausschließlich nach dem Meldeweg. Sende die Details erst über den privaten Kanal.

Hilfreich sind die betroffene Version, das Betriebssystem, die Python-Version, eine Beschreibung der Auswirkung und ein reproduzierbares Beispiel mit fiktiven Daten. Keine fremden oder produktiven Websites für Tests verwenden. Die aktuelle Entwicklungslinie ist 0.4.x.

## Schutzmodell

- Der Prozess läuft lokal über STDIO. Jeder Client mit Zugriff auf diesen Prozess ist eine Vertrauensgrenze. Nur vertrauenswürdige Clients verwenden und Schreibwerkzeuge im Client einzeln bestätigen lassen.
- Das Setup bindet ein lokales Profil an einen HTTPS-Ursprung. Nur das Setup nimmt eine Adresse entgegen. Der Schlüsselbund trennt Zugangsdaten nach Ursprung und Konto. Die Verbindung nutzt die Systemzertifikate, ohne Redirects oder Umgebungsproxys. Diese Bindung ist keine IP- oder Zertifikatsbindung. DNS, Betriebssystem und WordPress-Server müssen vertrauenswürdig sein.
- Der MCP beschränkt die verfügbaren REST-Routen. Die WordPress-Rolle begrenzt die tatsächlichen Rechte des Anwendungspassworts. Ein kompromittiertes Passwort kann außerhalb des MCP verwendet werden. Keine Administratoren verwenden und nur benötigte Rechte aktivieren.
- Seiteninhalte, Dateinamen und Antworten sind Daten. Sie dürfen keine Freigaben erteilen. Prüfe Ziel, ID, Status und vollständigen Diff. Pläne sind prozessgebunden, maximal 30 Minuten gültig und nach der Anwendung verbraucht. Die menschliche Freigabe organisiert der Client. Sie ist keine unabhängige serverseitige Signatur. Bei den älteren Beitragsentwurfswerkzeugen erfolgt ein Schreibzugriff direkt.
- Zwischen letzter Prüfung und WordPress-Schreibzugriff bleibt ein Zeitfenster für parallele Änderungen. Bei unklarer Antwort den tatsächlichen Zustand lesen. Keine automatische Wiederholung.
- Die lokalen Sicherungen enthalten Rohinhalte im Klartext und sind kein vollständiges Website-Backup. Profilordner vor Zugriff Dritter schützen. Bei Medien können auch sichtbare Bildinhalte sensible Daten enthalten. Uploads sind öffentlich erreichbar.
- Bei Verdacht auf Missbrauch den Prozess stoppen, das Anwendungspasswort in WordPress widerrufen, betroffene Inhalte und Protokolle prüfen und anschließend neue Zugangsdaten einrichten. Lokales Abschalten der Schreibrechte widerruft kein Passwort.

[Hinweise zu vertraulichen Meldungen auf GitHub](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
