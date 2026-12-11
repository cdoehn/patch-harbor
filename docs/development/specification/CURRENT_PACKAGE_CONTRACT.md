# Aktueller Paketvertrag: genau eine Version, keine Migration

Dieser Vertrag ersetzt alle früheren Zusagen zur Paket-, Handoff- und
Replay-Kompatibilität. Historische Spezifikationen und Nachweise bleiben
Dokumentation ihrer damaligen Stände und aktivieren keine alten Leser.

## Versionsbindung

PatchHarbor verarbeitet State-, Task- und Result-Bundles ausschließlich für die
eigene Produktversion und im jeweils aktuellen Format. `patchharbor_version`
ist ein verpflichtendes Zeichenkettenfeld in `task.json` und `manifest.json`.
Es muss exakt der Version des ausführenden Werkzeugs entsprechen, einschließlich
Patch- und Entwicklungsversionsbestandteilen. Maßgeblich ist das laufende
Werkzeug, nicht GitHub, der Dateiname oder die Version des bearbeiteten Projekts.

Fehlende, ältere, neuere oder typfalsche Versionsangaben werden abgelehnt.
Produkt- und Formatversion werden unabhängig geprüft. Gleiche Formatnummern
heben eine abweichende Produktversion nicht auf. Dieselbe Produktversion
berechtigt nicht zur Verwendung eines abgelösten Formats.

Task-Erkennung, Inspect, Validate, Pack mit Referenz, Execute, automatische
Watcher-Auswahl, Referenz-/Snapshot-Leser und Starthelfer dürfen die Grenze nicht
umgehen. Eine unpassende Version wird vor Entrypoint-Start und Veränderungen
am Zielrepository abgelehnt. Der Monitor zeigt den Versionskonflikt an.
Bloße Dateityperkennung ist kein Validierungs- oder Ausführungsnachweis.

## Aktuelle Formate

| Bestandteil | Einziger unterstützter Vertrag |
| --- | --- |
| TaskBundle | Format 3, acht Pflichtfelder einschließlich `patchharbor_version` |
| StateBundle | Format 5, Marker `patch-harbor-state-bundle`, Operation `bundle` |
| ResultBundle | Format 5, verpflichtende `patchharbor_version` |
| Environment | Format 3, zwei separate Helfer jeweils mit Pfad, Größe und SHA-256 |
| Runtime-Metadaten | Format 3; `task_formats: [3]`, `state_formats: [5]`, `result_formats: [5]` |
| Pack / Inspect / Validate JSON | Ausgabeversion 4 |
| Bundle JSON | Ausgabeversion 2, `state_bundle_path` und `state_bundle_status` |
| Execute JSON | Ausgabeversion 2 |
| Replay-Ablage | Schema 5; keine Leser für Schema 1–4 |
| Core-PYZ | Ein aktuelles Profil mit Python-Untergrenze 3.10 und beiden Pflichthelfern |

Runtime-Metadaten und eingebettete PYZ müssen dieselbe Produktversion wie das
State oder Result und das verarbeitende Werkzeug tragen. Auch `runtime unavailable` hat
eine bekannte Produktversion; fehlende Runtime-Bytes verhindern diesen
Versionsvergleich nicht. Der eigenständig verteilte Starthelfer trägt seine
Version als beim Build geprüfte Konstante. Seine Vorprüfung führt keine
beschriebene Runtime aus und ersetzt keine vollständige native Referenzprüfung.

## Eindeutige Paketrollen

State und Result sind passive Repository-Referenzen mit derselben vollständigen
Snapshotstruktur. State trägt `patch-harbor-state-bundle`, Operation `bundle` und
Begleittyp `State`; Result trägt `patch-harbor-result-bundle`, Operation `execute`
und Begleittyp `Result`. Die drei Angaben müssen übereinstimmen. Auch ein
Dry-Run oder eine abgelehnte/fehlgeschlagene Ausführung bleibt ein Result.
Nur Task ist ausführbar. State enthält weder Entrypoint-Ausführung noch eine
Task-/Commit-Receipt und kann keinen Replay-Versuch als erfolgreich bestätigen.

`bundle` behält seinen CLI-Namen; `--json` liefert den State-Pfad und den Status
seiner Veröffentlichung. `api.read_reference_snapshot` liest beide Referenzarten
als `ReferenceSnapshot` mit `bundle_kind: ReferenceBundleKind`. Fehler heißen
`ReferenceSnapshotError`; `SnapshotErrorCode.INVALID_REFERENCE` bezeichnet eine
ungültige Referenz. Es gibt keine alten API-Aliase. Aktuelle interne gemeinsame
Leser heißen `reference_reader`; Repository-Dateien werden nur einmal erfasst.

## Keine Migration

Es gibt keine Konverter, Lesemigration, Feldübersetzung, stillschweigende
Umetikettierung oder automatische Reparatur abgelöster Formate. Unpassende
Pakete werden weder ausgeführt noch als erfolgreiche Archiv-/Recovery-Belege
verwendet. Ihre Dateien bleiben erhalten.

Ein nicht unterstütztes Replay-Schema wird unverändert abgelehnt. Es darf nicht
automatisch durch einen leeren Zustand ersetzt werden. Ein unverändertes
aktuelles Registry-, Konfigurations- oder Zustandsschema kann weiterverwendet
werden; das ist keine Migration. Lockidentitäten und vollständige
Repository-Bindungen bleiben unverändert.

Nach einem Werkzeugwechsel wird für weitere Tasks ein neues State Bundle direkt aus
dem tatsächlichen Repository erzeugt: `patchharbor bundle REPOSITORY`. Alte
Resultdateien werden dafür nicht konvertiert. Eine erforderliche frische
Entwicklungsumgebung wird ausdrücklich initialisiert; Replay-Nachweise werden
nicht automatisch gelöscht.

## Erhaltene Oberflächen und Bezeichnungen

Öffentliche CLI-Aliase bleiben erhalten. `patchharbor apply` delegiert an
denselben aktuellen Execute-Pfad und akzeptiert keine alten Pakete.
`api.run_scripts`, `patchharbor fs run` und ScriptBundle bleiben als eigenständiger,
deprecated Skriptweg erhalten. Dieser ausdrücklich ausgenommene Weg ist nicht
produktversionsgebunden und ist kein alternativer State-/Task-/Result-Leser.

Interne Namen für Task-Ausführung, Starter, Worker, Testhelfer und Testfälle
verwenden `execute`. Fachliche Git-Operationen wie `git apply` behalten ihren
Namen. Python 3.10/3.11 und native Windows-Unterstützung bleiben erhalten.

## Explizite Ressourcenfreigabe

Der manuelle CLI-Schalter `--force` und das boolesche API-Schlüsselwort
`force=True` heben ausschließlich Byte-/Mengengrenzen des jeweiligen Aufrufs auf.
Sie stammen niemals aus Paketdaten oder Konfiguration. Der
[Größenvertrag](../bundle-size-limits.md) gilt für Erzeugung, Referenzlesen,
Pack, Validierung und manuelles Execute samt Result-Veröffentlichung.
Version, Format, Hashes, Pfade, Bindung, Replay und Locks bleiben unverändert.
Watcher und automatisches Execute behalten ihre Standardgrenzen.

## Nachweise

Historische erfolgreiche Ausführungsmatrizen und eingefrorene alte PYZs sind
keine Release-Anforderung. Aktuelle Tests prüfen dagegen fehlende, ältere und
neuere Versionen, Versionswidersprüche, alte Formate und unveränderte Dateien
bei Ablehnung. Integrität, Pfad-/ZIP-Grenzen, Replay, Locks, Bindung und aktuelle
Script-Runner-/Alias-Funktionen werden weiterhin geprüft.

## Current scan and evidence contracts

The local SQLite classification cache is disposable and separate from replay.
Every lookup follows a fresh complete SHA-256 read; size/mtime cannot grant a
hit. Exact build/version/policy identities partition cached facts. Cache failure
falls back to native classification, and selected Tasks are fully revalidated
before execution. See [scan-cache.md](../scan-cache.md).

Development test and CI build reports support only their current format 2,
including explicit stable proof assignments and artifact roles. Old report
formats and frozen legacy test-name mappings are not migrated. Historical files
remain evidence of their original builds, not gates for current commits.

## Chat-Ausgabetool ab Produktversion 2.0.5

Der aktuelle Handoff enthält neben `tools/pyz_bootstrap.py` auch das eigenständig
laufende `tools/chat_output.py`. `environment.json` bindet beide Dateien mit
jeweils exaktem Pfad, Bytezahl und vollständigem SHA-256; `chat_output` ist
verpflichtend. Die aktuelle Runtime-Rezeptur enthält beide Helfer als Ressourcen.
Im Task liegen die passiven Handoff-Dateien unter dem reservierten
Handoff-Verzeichnis und sind keine Payload und kein Entrypoint.

Die Chat Instructions verweisen für WARNUNG, STOP und PATCH BEREIT auf das Tool.
Masken werden nicht als zweite Implementierung kopiert. Die englische CLI
beschreibt Befehle, Felder, Fehler, Exitcodes und Beispiele; `--help --json`
liefert maschinenlesbare Hilfe. Strukturierte Ergebnisse und Fehler erscheinen
mit `--json` ohne ANSI oder zusätzliche stdout-Ausgaben. Gerenderter Chattext
steht im Feld `rendered`. Das Tool prüft die tatsächliche ZIP und ihren Hash;
die native Paketvalidierung und tatsächliche Test-/Transfernachweise ersetzt es
nicht. Geplante Tests sind keine bestandenen Tests. Bestätigte Zustellungen
benötigen einen expliziten Nachweis; das Tool führt keine Zustellung aus.

## Systempaket und Präsentation

Das volle Ubuntu-DEB installiert CLI, öffentlichen Python-API-Vertrag und
Watcher ohne Start oder Autostart. Bash-Completion und Manpages werden aus den
CLI-Parsern erzeugt. Release-Gates binden DEB, Wheel, kanonische PYZ,
Installationsnachweise und Provenienz an denselben Produktstand. Eine reine
Debian-Paketrevision ändert die Produktversion und kanonische PYZ nicht und
überschreibt keine frühere Datei oder Tag. APT veröffentlicht ausschließlich
signierte Indizes und verifizierte, unveränderliche Paketdateien.

Die tatsächlich ausgewählte Execution-Bundle-Datei wird in menschlicher
farbiger Ausgabe mit einem eigenen Apricot-Akzent markiert. Nicht ausgewählte
Kandidaten erhalten diese Markierung nicht; `--plain`, `--no-color`, `NO_COLOR`,
Umleitung und JSON behalten ihre vorgesehenen Ausgabeverträge.
