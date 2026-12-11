# Kompakte Chat-Anleitung und separater Starthelfer

Der aktive Vertrag verwendet State 5 / Task 3 / Result 5 und Begleitdatenformat 3.
Es gilt [genau eine Produktversion, keine Migration](specification/CURRENT_PACKAGE_CONTRACT.md).
Frühere Begleitdatenpaare werden abgelehnt.
Leser, die Format 3 nicht kennen, lehnen es ab. Es gibt kein stilles Entfernen
der Zusatzdatei, keinen Konverter und keine Lockerung von Bindung oder Replay.

## Ablage und Validierung

| Ressource | State-/Result-ZIP | Task-ZIP |
| --- | --- | --- |
| Anleitung | `CHAT_INSTRUCTIONS.md` | `PATCHHARBOR_META/CHAT_INSTRUCTIONS.md` |
| Umgebung | `environment.json` | `PATCHHARBOR_META/environment.json` |
| Starthelfer | `tools/pyz_bootstrap.py` | `PATCHHARBOR_META/tools/pyz_bootstrap.py` |

Environment 3 verlangt genau diesen relativen Helferdeskriptor:
`bootstrap: {path: "tools/pyz_bootstrap.py", size: <integer>, sha256: <full hash>}`.
Die Größe ist die Bytezahl, kein Boolean; der Hash ist SHA-256 über die exakten
Helferbytes. Zusätzliche/fehlende reservierte Dateien, falsche Großschreibung,
abweichende Pfade, ungültige UTF-8-/BOM-/Größenwerte oder falsche Hashes sind Fehler.
Je Begleitdatei gelten standardmäßig höchstens 128 KiB; die explizite
[Größenfreigabe](bundle-size-limits.md) hebt nur dieses Ressourcenbudget auf. Task-Metadaten dürfen vollständig fehlen; teilweise oder ältere Begleitdaten
werden abgelehnt.

Die Dateien sind passive Metadaten, keine Entrypoints und keine Repository-Payloads.
Normale Root-Dateien eines Tasks sind Payloads; deshalb den Helfer dort niemals
unter `tools/` ablegen. Im Referenzbundle ist `base/tools/` separat und unverändert.
Öffnen, Inspizieren, Validieren und Packen importieren oder starten den Helfer nicht.

## Produzent und Distribution

Einzige gepflegte Quelle: `tools/pyz_bootstrap.py`. Der Build prüft dessen Syntax
und Capability-Literale statisch. `scripts/render_chat_bootstrap.py --write`
aktualisiert nur diese Literale; `--check` und Buildhooks schreiben nichts.
Die Vorlage verweist auf die Datei und enthält keine ausführbare Kopie.

Wheel und sdist tragen die Quelldatei. Das Wheel enthält zusätzlich normalisierte
LF-Bytes unter `patchharbor/_runtime/tools/pyz_bootstrap.py`; dieselben Bytes gehören
zum geschlossenen PYZ-Inventar, zu Recipe-Hashes und Producer-ID. Unvorbereiteter
Source-Modus liest nur den Helfer seines eigenen geladenen Modulbaums. Keine
Auswahl aus CWD, fremden Repositories, fremden Installationen oder dem Internet.

Execute erfasst Anleitung, Helfer und Runtime vor möglichen Selbständerungen.
Der gemeinsame Referenz-Writer verwendet diese erfassten Bytes. Scheitert nur die optionale
Runtime, müssen erforderliche Ressourcen weiter gegen dieselbe Producer-ID und
Recipe-Einträge nachgewiesen werden. Kein späteres Nachladen beliebiger neuer
Bytes. Fehlende Pflichtressourcen verhindern eine unvollständige Veröffentlichung.

Die bestehende PYZ-Rezeptversion lässt den Helfer als benannte Ressource zu;
alte 2.0-PYZ ohne separate Ressource bleiben als Daten lesbar. Neue Erzeuger und
Releaseprüfungen verlangen sie. Ein alter Produzent kann keinen Helfer erfinden.
Die neue äußere ZIP-Grenze von 250.012 erhält 250.000 Snapshotdateien plus zwölf
maximale Begleiteinträge; alle übrigen Budgets und Sicherheitsprüfungen bleiben.

## Inhalt und Vertrauensgrenze

Der erzeugte Kopf enthält nur Repositoryname, Bundleart/-name, einen Verweis auf
die vollständige `environment.json` und passend zitierte lokale Befehle. Vollständige
Zielinformationen bleiben ohne Verlust in JSON. Pfade gelten für den Zielrechner,
`null` bleibt unbekannt, die verbindliche Bindung kommt aus `context.json`.
Unbekannte erlaubte Zusatzwerte werden erhalten. Markdown-Daten werden escaped;
Kontrollzeichen in Pfaden erzeugen keine ausführbaren Beispiele.

Die Vertrauensprüfung vor dem expliziten Start bleibt erforderlich. Ein Hash im
selben unbekannten Paket authentifiziert niemanden. Der Standardbibliothek-Helfer
prüft nur Runtime-Beschreibung/Artefakt; seine positive Vorprüfung ist keine native
Vollprüfung des Referenzbundles. Erst `pack`/`validate` prüfen die vollständige Referenz.
`unavailable` und technische Startfehler bleiben aktuelle Fälle mit dokumentiertem
sicherem Fallback, nicht eine Erlaubnis zum Umgehen ungültiger Repositorydaten.

## Source organization and acceptance

The maintained template is `docs/development/templates/CHAT_INSTRUCTIONS.md`;
the independent helper remains `tools/pyz_bootstrap.py`. Installed resources and
bundle member names above remain unchanged. The PEP 517 build, source loader,
release audit and artifact tests use the relocated source paths.

Behavioral gates check exact resources, provenance, SHA-256, versions and native
handoff acceptance. They do not test Markdown appearance. See
[workflow.md](workflow.md) for Dev/Apply separation and [runtime-bootstrap.md](runtime-bootstrap.md)
for the trust boundary. Older templates and format descriptions live in Git
history and are not shipped as alternative current instructions.

## Chat output tool

Current handoffs also carry `tools/chat_output.py`. The `chat_output` descriptor
in `environment.json` binds its relative path, byte length and SHA-256. It is
pinned before Execute and included in the canonical wheel/PYZ recipe; Task
metadata keeps it outside repository payloads. Missing or changed tool bytes
are invalid current handoffs. No older-package migration is provided.

The standalone tool owns warning, STOP and readiness rendering. Its English
CLI and JSON help describe all inputs, examples, errors and machine output.
The chat contract contains only invocation guidance for these masks. The
renderer checks the actual bundle hash and separates planned tests from
observed results; native package validation remains the caller's responsibility.
