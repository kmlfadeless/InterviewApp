# Datenschutzerklärung – InterviewApp (interview.lozhkin.dev)

Stand: Dezember 2026 · Diese Erklärung gilt für die selbst gehostete Version unter **interview.lozhkin.dev**. Für die
Lernversion auf Streamlit Community Cloud gilt deren eigene Datenschutzerklärung (dort in der App verlinkt).

## 1. Verantwortlicher

Kostiantyn Lozhkin, Berlin, Deutschland · E-Mail: [kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev)

Die vollständige Postanschrift steht im [Impressum](https://lozhkin.dev/de/impressum/) (Name, Postleitzahl, Ort und
Land; Straße und Hausnummer über „Vollständige Postanschrift anzeigen“). Ein Datenschutzbeauftragter ist nicht
bestellt (nicht erforderlich).

## 2. Worum es geht

InterviewApp ist ein nicht-kommerzielles, experimentelles Lernprojekt, entstanden während einer
Weiterbildung. Sie können damit Vorstellungsgespräche üben: Die App erzeugt mit Hilfe von KI-Modellen Fragen,
bewertet Ihre Antworten und gibt Hinweise. **Sie interagieren dabei mit einem KI-System.** Die Ergebnisse können
fehlerhaft sein und sind keine professionelle Beurteilung; die App ist nicht für Personalentscheidungen gedacht.

Es gibt kein Benutzerkonto, keine Werbung, kein Tracking-Skript und keine Cookies zur Analyse; das einzige Skript eines
Dritten ist die Bot-Prüfung von Cloudflare (Abschnitt 6). Die Reichweite wird nur serverseitig aus den Logfiles gemessen
(Abschnitt 5). Inhalte, die Sie eingeben, werden **nicht** auf dem Server gespeichert – weder auf der Festplatte noch in
einer Datenbank noch in Logdateien (siehe Abschnitt 7).

## 3. Hosting

Die App läuft in einem Docker-Container auf einem virtuellen Server der Contabo GmbH, Aschauer Straße 32a,
81549 München, Deutschland, Standort des Servers: Europäische Union. Contabo verarbeitet die Daten in meinem Auftrag
auf Grundlage eines Vertrags zur Auftragsverarbeitung (Art. 28 DSGVO). Der Webserver nginx nimmt die Verbindungen
entgegen (HTTPS) und leitet sie an die App weiter.

## 4. Server-Logfiles

Bei jedem Aufruf speichert nginx IP-Adresse, Datum und Uhrzeit, Hostname und Pfad einschließlich Parametern,
Statuscode und Datenmenge, Referrer und User-Agent. Tritt ein Fehler auf, protokolliert der Server zusätzlich eine
Fehlermeldung mit IP-Adresse und aufgerufener Adresse (Error-Log). Die App selbst überträgt Ihre Eingaben über eine
WebSocket-Verbindung; sie erscheinen daher **nicht** in diesen Logfiles.

**Zweck:** Auslieferung der App, Stabilität und Sicherheit des Servers (z. B. Abwehr von Angriffen und Missbrauch),
Fehleranalyse. Die Logfiles werden dazu auf demselben Server automatisiert ausgewertet (Übersicht über Zugriffe,
Crawler und verdächtige Anfragen; die Übersichten zeigen gekürzte IP-Adressen, nur der Bericht über verdächtige
Anfragen enthält vollständige IP-Adressen). IP-Adressen, die wiederholt typische Angriffsziele aufrufen (z. B. nicht
vorhandene Login- oder Konfigurationsseiten), werden automatisch für höchstens 24 Stunden gesperrt.

**Rechtsgrundlage:** Art. 6 Abs. 1 lit. f DSGVO; mein berechtigtes Interesse ist der sichere und fehlerfreie Betrieb.
**Speicherdauer:** Die Logfiles werden täglich rotiert und nach spätestens 8 Tagen automatisch gelöscht; die
Übersichten werden stündlich aus den noch vorhandenen Logfiles neu erstellt. Sperren werden mit der IP-Adresse in
einem eigenen Protokoll festgehalten, das nach spätestens 5 Wochen gelöscht wird.

**Zugriff nach Ländern:** Anfragen aus bestimmten Ländern werden nicht beantwortet. Dazu ermittelt der Server bei
jeder Anfrage das Land der IP-Adresse anhand einer auf dem Server gespeicherten Datenbank (DB-IP Lite); das Land wird
nicht gespeichert, und es werden keine Daten an Dritte übermittelt. Rechtsgrundlage: Art. 6 Abs. 1 lit. f DSGVO;
mein berechtigtes Interesse ist die Entscheidung, in welchen Ländern ich die App anbiete.

## 5. Reichweitenmessung (serverseitig, ohne Cookies)

Um zu erfahren, wie oft die App genutzt wird, werte ich die Server-Logfiles mit der Open-Source-Software Matomo aus,
die ich selbst auf demselben Server betreibe. Im Einzelnen:

- Für die Reichweitenmessung wird auf Ihrem Gerät nichts gespeichert oder ausgelesen: keine Cookies, kein
  Tracking-Skript. Ausgewertet werden nur Anfragen, die Ihr Browser ohnehin sendet, und zwar nur drei Arten davon:
  das Laden der App, das Öffnen dieser Datenschutzerklärung und der Download des Ergebnis-PDFs (Zeitpunkt,
  aufgerufene Adresse einschließlich Parametern, Referrer ohne seine Parameter, User-Agent).
- Was Sie in der App tun – Eingaben, Lebenslauf, Fragen, Antworten, Ergebnisse –, läuft über die WebSocket-Verbindung
  und wird **nicht** gemessen.
- Die IP-Adresse wird **vor** der Übernahme in Matomo gekürzt (IPv4: letztes Byte entfernt, IPv6: auf die ersten
  48 Bit). Matomo speichert höchstens die ersten zwei Bytes einer IPv4-Adresse bzw. die ersten 48 Bit einer
  IPv6-Adresse.
- Matomo fasst Anfragen anhand der gekürzten IP-Adresse und des User-Agents zu Besuchen zusammen. Die Daten sind
  daher **pseudonymisiert, nicht anonymisiert**: Ihr Name und Ihre vollständige IP-Adresse werden nicht gespeichert,
  zusammen mit Zeitpunkt, User-Agent und den aufgerufenen Seiten können die Besuchsdaten aber weiterhin
  personenbezogen sein.
- Land, Region und Stadt werden grob aus der gekürzten IP-Adresse anhand einer auf dem Server gespeicherten
  Datenbank (DB-IP Lite) abgeleitet; es werden keine Daten an Dritte übermittelt.
- Es werden keine websiteübergreifenden Nutzerprofile gebildet.

**Rechtsgrundlage:** Art. 6 Abs. 1 lit. f DSGVO. Mein berechtigtes Interesse ist es, die Reichweite und Nutzung
meines Lernprojekts zu verstehen und es zu verbessern.

**Speicherdauer:** Einzelne Besuchsdaten werden nach 180 Tagen gelöscht; der Löschlauf erfolgt mindestens alle
7 Tage. Danach bleiben nur zusammengefasste Statistiken (z. B. Aufrufe pro Tag), die sich nicht auf einzelne Besuche
beziehen. Tägliche Sicherungen auf demselben Server werden nach 14 Tagen gelöscht, sodass einzelne Besuchsdaten
insgesamt höchstens etwa 201 Tage vorhanden sind.

**Widerspruch:** Sie können der Reichweitenmessung jederzeit widersprechen (Art. 21 DSGVO), z. B. per E-Mail. Da ich
Besucher nicht identifizieren kann (Art. 11 DSGVO), kann ich Ihren Widerspruch nur umsetzen, wenn Sie mir mitteilen,
woran ich Ihre Anfragen erkenne (z. B. IP-Adresse und Zeitraum).

## 6. Nutzung der App und Übermittlung an KI-Anbieter

Wenn Sie die KI-Funktionen nutzen, werden die dafür nötigen Inhalte an **OpenRouter, Inc.**, 169 Madison Avenue,
New York, NY 10016, USA, übermittelt und von dort an den Anbieter des gewählten KI-Modells weitergeleitet:

- die eingegebene Stellenbezeichnung und Stellenbeschreibung,
- die Interviewfragen, Ihre Antworten und die Bewertungen (für Auswertung und Zusammenfassung),
- falls Sie einen Lebenslauf hochladen: dessen Text und das daraus erstellte Profil (Abschnitt 8),
- die gewählte Sprache und die Interview-Einstellungen.

Ihre IP-Adresse wird **nicht** an OpenRouter übermittelt; die Anfragen stellt der Server. Je nach gewähltem Modell
verarbeiten folgende Anbieter die Inhalte (Stand der Konfiguration: Dezember 2026):

| Modell | Anbieter (über OpenRouter) |
|---|---|
| GPT-6 Luna (OpenAI) | Microsoft Azure |
| Claude Haiku 5.5 (Anthropic) | Google Cloud Vertex AI oder Amazon Bedrock |
| Mistral Small 4 (Mistral AI) | Mistral AI (Frankreich) |

Die App fordert bei OpenRouter ausschließlich Endpunkte an, die nach Angaben von OpenRouter Ein- und Ausgaben nicht
speichern („Zero Data Retention“) und nicht zum Training verwenden (`zdr: true`, `data_collection: deny`); ein
Ausweichen auf andere Anbieter findet nicht statt. Nach eigenen Angaben speichert OpenRouter keine Inhalte, aber
Metadaten der Anfragen (z. B. Tokenanzahl, Kosten, Dauer) und prüft Anfragen automatisiert auf Darstellungen
sexuellen Kindesmissbrauchs; als verdächtig erkannte Inhalte können dafür aufbewahrt werden. Den genauen Ort der
Verarbeitung bei OpenRouter und den Modellanbietern kann ich nicht garantieren; Daten werden insbesondere in die USA
und möglicherweise in weitere Länder außerhalb der EU übermittelt.

**Drittlandübermittlung:** Für OpenRouter ist mir keine Zertifizierung nach dem EU-US Data Privacy Framework bekannt.
OpenRouter bezieht in seine [Nutzungsbedingungen](https://openrouter.ai/terms) ein
[Data Processing Agreement](https://openrouter.ai/data-processing-agreement) mit EU-Standardvertragsklauseln ein.
Bei Übermittlungen in Drittländer besteht das Risiko, dass Behörden dort auf die Daten zugreifen und Ihre Rechte
schwerer durchsetzbar sind. Geben Sie deshalb bitte **keine vertraulichen oder sensiblen Informationen** ein.

**Rechtsgrundlage:** Art. 6 Abs. 1 lit. b DSGVO (Bereitstellung der von Ihnen angeforderten Funktion) bzw. Art. 6
Abs. 1 lit. f DSGVO. Weitere Informationen: [Datenschutzerklärung von OpenRouter](https://openrouter.ai/privacy).

### Bot-Prüfung (Cloudflare Turnstile)

Wenn Sie die Startseite öffnen, führt sie Cloudflare Turnstile aus, einen Dienst der **Cloudflare, Inc.**,
101 Townsend St., San Francisco, CA 94107, USA, der prüft, dass die App von einem Menschen und nicht von einem
automatisierten Programm genutzt wird; die KI-Funktionen können erst nach bestandener Prüfung genutzt werden (einmal pro
Sitzung; die Seiten Datenschutz und Nutzungsbedingungen laden sie nicht). Das schützt die kostenpflichtigen KI-Anfragen
vor automatisiertem Missbrauch.

**Was verarbeitet wird:** Ihr Browser lädt ein Skript von Cloudflare (`challenges.cloudflare.com`) und führt dort die
Prüfung aus. Laut Cloudflares [Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/)
verarbeitet Turnstile dabei Signale Ihres Browsers wie Ihre IP-Adresse, den TLS-Fingerabdruck und den User-Agent sowie
den Websiteschlüssel und die Adresse der App; was Sie auf der Seite eingeben, liest Turnstile nicht. Um das Ergebnis zu
bestätigen, sendet die App an Cloudflare nur das Einmal-Token der Prüfung und Ihre IP-Adresse – niemals Ihre Eingaben,
Ihren Lebenslauf, Fragen oder Antworten. Die App merkt sich nur in der laufenden Sitzung, dass die Prüfung bestanden
wurde.

**In Ihrem Browser:** Turnstile speichert einen Eintrag (`cf.turnstile.u`) im lokalen Speicher Ihres Browsers für die
Domain von Cloudflare. Die cookiebasierte Vorab-Freigabe (Pre-Clearance) von Cloudflare nutzt die App nicht.

**Rolle von Cloudflare:** Laut Turnstile Privacy Addendum verarbeitet Cloudflare die Signale für die Bot-Prüfung als
Auftragsverarbeiter in meinem Auftrag. Darüber hinaus nutzt Cloudflare sie als eigenständig Verantwortlicher, um die
Bot-Erkennung von Turnstile zu verbessern, gestützt auf eigene berechtigte Interessen; für diese Verarbeitung ist
Cloudflare verantwortlich, erreichbar über den Datenschutzbeauftragten unter
[dpo@cloudflare.com](mailto:dpo@cloudflare.com).

**Übermittlung in die USA:** Cloudflare kann die Daten in den USA verarbeiten. Nach eigenen Angaben ist Cloudflare
nach dem EU-US Data Privacy Framework zertifiziert; die Übermittlung erfolgt dann auf Grundlage des
Angemessenheitsbeschlusses der Europäischen Kommission (Art. 45 DSGVO). Soweit dieser nicht greift, stützt sich
Cloudflare auf die EU-Standardvertragsklauseln (Art. 46 Abs. 2 lit. c DSGVO).

**Rechtsgrundlage:** Art. 6 Abs. 1 lit. f DSGVO; mein berechtigtes Interesse ist der Schutz der App und ihres
begrenzten Budgets vor automatisiertem Missbrauch. Das Speichern des Eintrags in Ihrem Browser und das Auslesen der
Signale sind unbedingt erforderlich, um die von Ihnen gewünschten KI-Funktionen bereitzustellen, die erst nach der
Prüfung verfügbar sind (§ 25 Abs. 2 Nr. 2 TDDDG). Weitere Informationen:
[Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/),
[Datenschutzerklärung von Cloudflare](https://www.cloudflare.com/privacypolicy/).

## 7. Was die App selbst speichert

- **Sitzungsdaten:** Ihre Eingaben, der Lebenslauf, Fragen, Antworten und Ergebnisse liegen nur im Arbeitsspeicher
  der laufenden Sitzung. Sie verschwinden, wenn Sie die Sitzung schließen bzw. sie abläuft, oder sofort über
  „Meine Daten löschen“ am Seitenende. Das PDF mit den Ergebnissen wird nur für Ihren Download erzeugt.
- **Nutzungszähler zur Kostenbegrenzung:** Damit die Kosten der KI-Anfragen begrenzt bleiben, zählt die App die
  Kosten pro Besucher und Tag in einer MariaDB-Datenbank auf demselben Server. Gespeichert wird nur ein
  pseudonymer Schlüssel (HMAC-Hash aus IP-Adresse und Datum mit geheimem Schlüssel; die IP-Adresse selbst wird
  nicht gespeichert), die Kostensumme, ob ein Zugangscode freigeschaltet wurde, die Zahl falscher Codes und eine
  kurzlebige Sperre gegen parallele Anfragen. Die Einträge werden nach spätestens 2 Tagen gelöscht.
  **Rechtsgrundlage:** Art. 6 Abs. 1 lit. f DSGVO (Schutz vor Missbrauch und unbegrenzten Kosten).
- **Technische Protokolle der App** enthalten nur Ereignisse wie Fehlertypen, keine Inhalte.
- **Im Browser:** ein technisch notwendiges Cookie (`_streamlit_xsrf`) zum Schutz von Datei-Uploads und technische
  Einstellungen der Oberfläche im lokalen Speicher (§ 25 Abs. 2 Nr. 2 TDDDG); was Cloudflare Turnstile für die
  Bot-Prüfung speichern kann, steht in Abschnitt 6. Die Nutzungsstatistik von Streamlit ist abgeschaltet.

**Links zu Stellenanzeigen:** Wenn Sie einen Link zu einer Stellenanzeige bei Greenhouse, Lever oder Ashby
einfügen, ruft der Server genau diese eine Anzeige bei der Plattform ab (bei Greenhouse und Lever über deren
öffentliche Job-Board-Schnittstellen). Die Plattform sieht die IP-Adresse des Servers, nicht Ihre, und erhält außer
der Adresse der Anzeige keine Daten über Sie. Der Text der Anzeige geht anschließend wie eine selbst eingegebene
Beschreibung an das KI-Modell (Abschnitt 6). Anzeigen auf anderen Websites werden nicht abgerufen; Sie können deren
Beschreibung stattdessen einfügen.

## 8. Lebenslauf (optional)

Das Hochladen eines Lebenslaufs ist freiwillig. Erst nach Ihrer ausdrücklichen Einwilligung (Häkchen über dem
Upload-Feld) wird der Text aus der PDF-Datei auf dem Server gelesen und zur Analyse wie in Abschnitt 6 beschrieben an
OpenRouter und den Anbieter des gewählten Modells übermittelt. Die Datei selbst wird nicht gespeichert.

**Rechtsgrundlage:** Ihre Einwilligung (Art. 6 Abs. 1 lit. a DSGVO; soweit der Lebenslauf besondere Kategorien
personenbezogener Daten enthält, z. B. Gesundheitsangaben, Art. 9 Abs. 2 lit. a DSGVO). Sie können die Einwilligung
jederzeit widerrufen, indem Sie das Häkchen entfernen: Die App bricht die weitere Verarbeitung ab und entfernt den
Lebenslauf und das Profil aus der Sitzung. Die Rechtmäßigkeit der bis dahin erfolgten Verarbeitung bleibt unberührt.

**Bitte entfernen Sie vor dem Hochladen alles, was nicht nötig ist** (Anschrift, Telefonnummer, Geburtsdatum, Foto,
Angaben zu Gesundheit, Religion o. Ä.), oder verwenden Sie einen fiktiven bzw. anonymisierten Lebenslauf. Die App
bietet dafür einen erfundenen Demo-Lebenslauf an.

## 9. Ausgaben der KI, automatisierte Entscheidungen

Fragen, Punktzahlen, Bewertungen und Empfehlungen werden automatisiert von KI-Modellen erzeugt. Sie dienen nur Ihrer
eigenen Übung, haben keine rechtliche oder ähnlich erhebliche Wirkung und werden an niemanden weitergegeben. Eine
automatisierte Entscheidung im Sinne von Art. 22 DSGVO findet nicht statt.

## 10. Kontakt per E-Mail

Wenn Sie mir eine E-Mail schreiben, verarbeite ich Ihre Adresse und den Inhalt Ihrer Nachricht, um zu antworten.
**Rechtsgrundlage:** Art. 6 Abs. 1 lit. f DSGVO (Beantwortung von Anfragen), bei Anfragen zu einem möglichen
Arbeits- oder Vertragsverhältnis Art. 6 Abs. 1 lit. b DSGVO. Nachrichten werden gelöscht, sobald sie nicht mehr
benötigt werden und keine gesetzlichen Aufbewahrungspflichten bestehen.

E-Mails werden über Zoho Mail gespeichert und übertragen. Seit dem 22. Dezember 2026 liegt das Postfach im
EU-Rechenzentrum von Zoho (laut Zoho in Amsterdam, Niederlande, mit einem Ausweichstandort in Dublin, Irland), das
Zoho über die Zoho Corporation B.V., Beneluxlaan 4B, 3527 HT Utrecht, Niederlande, betreibt. Die Speicherung in der EU
schließt Übermittlungen in Drittländer nicht vollständig aus: Laut Zoho sind andere Unternehmen der Zoho-Gruppe,
insbesondere die Zoho Corporation Pvt. Ltd. in Indien, als Unterauftragsverarbeiter für das EU-Rechenzentrum tätig und
können auf die Daten zugreifen, etwa für Support und Fehlerbehebung. Für Indien besteht kein Angemessenheitsbeschluss
der Europäischen Kommission, und eine Vereinbarung mit Zoho mit geeigneten Garantien nach Art. 46 DSGVO (etwa
Standardvertragsklauseln) für solche Zugriffe habe ich derzeit nicht geschlossen.

## 11. Verschlüsselung

Die App ist ausschließlich über HTTPS erreichbar; auch die Verbindungen zu OpenRouter und Cloudflare sind
TLS-verschlüsselt.

## 12. Ihre Rechte

Sie haben das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung (Art. 18),
Datenübertragbarkeit (Art. 20) und **Widerspruch** gegen Verarbeitungen nach Art. 6 Abs. 1 lit. f DSGVO (Art. 21)
sowie das Recht, eine Einwilligung jederzeit zu widerrufen (Art. 7 Abs. 3). Eine formlose E-Mail an
[kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev) genügt. Da die App keine Inhalte speichert und die
Nutzungszähler und Besuchsdaten nur pseudonym vorliegen, kann ich Sie dort in der Regel nicht wiedererkennen.

Sie können sich bei einer Datenschutz-Aufsichtsbehörde beschweren (Art. 77 DSGVO), z. B. bei der Berliner
Beauftragten für Datenschutz und Informationsfreiheit, Alt-Moabit 59–61, 10555 Berlin,
[www.datenschutz-berlin.de](https://www.datenschutz-berlin.de/).

## 13. Pflicht zur Bereitstellung

Sie sind nicht verpflichtet, Daten bereitzustellen. Ohne die in Abschnitt 4 genannten Daten kann die App nicht
ausgeliefert werden; ohne die Inhalte aus Abschnitt 6 können die KI-Funktionen nicht genutzt werden; ohne
Lebenslauf funktioniert die App vollständig, nur ohne Fragen zum Lebenslauf.

Siehe auch: [Nutzungsbedingungen](?page=terms&lang=de) · [Impressum](https://lozhkin.dev/de/impressum/)
