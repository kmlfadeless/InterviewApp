# Datenschutzerklärung – InterviewApp (interview-kml.streamlit.app)

Stand: Dezember 2026 · Diese Erklärung gilt für die Version auf **Streamlit Community Cloud**
(interview-kml.streamlit.app). Für die selbst gehostete Version unter interview.lozhkin.dev gilt deren eigene
Datenschutzerklärung (dort in der App verlinkt).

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

Es gibt kein Benutzerkonto und keine Werbung. Die App selbst speichert Ihre Eingaben nicht dauerhaft (Abschnitt 6).

## 3. Hosting: Streamlit Community Cloud

Die App läuft auf **Streamlit Community Cloud**, einem kostenlosen Dienst der Snowflake Inc., USA. Snowflake stellt
die App bereit und verarbeitet dabei die Verbindungsdaten Ihres Browsers (u. a. IP-Adresse, Zeitpunkt, aufgerufene
Adresse, Browserangaben) sowie die Inhalte, die zwischen Ihrem Browser und der App übertragen werden. Snowflake
erhebt nach eigenen Angaben außerdem Nutzungsdaten über die Plattform und kann dafür eigene Cookies oder ähnliche
Techniken einsetzen; darauf habe ich keinen Einfluss.

Ich nutze den Dienst zu den Standardbedingungen von Streamlit Community Cloud; einen gesonderten Vertrag zur
Auftragsverarbeitung habe ich mit Snowflake nicht geschlossen, und den Ort der Verarbeitung kann ich weder wählen noch
überprüfen. Sie müssen davon ausgehen, dass Daten in den USA verarbeitet werden. Einzelheiten:
[Datenschutzhinweise von Snowflake/Streamlit](https://streamlit.io/privacy-policy).

**Rechtsgrundlage:** Art. 6 Abs. 1 lit. f DSGVO (kostenfreie Bereitstellung eines Lernprojekts).

## 4. Nutzung der App und Übermittlung an KI-Anbieter

Wenn Sie die KI-Funktionen nutzen, werden die dafür nötigen Inhalte an **OpenRouter, Inc.**, 169 Madison Avenue,
New York, NY 10016, USA, übermittelt und von dort an einen Anbieter des gewählten KI-Modells weitergeleitet:

- die eingegebene Stellenbezeichnung und Stellenbeschreibung bzw. der Text einer verlinkten Stellenanzeige,
- die Interviewfragen, Ihre Antworten und die Bewertungen (für Auswertung und Zusammenfassung),
- falls Sie einen Lebenslauf hochladen: dessen Text und das daraus erstellte Profil (Abschnitt 7),
- die gewählte Sprache und die Interview-Einstellungen.

Ihre IP-Adresse wird **nicht** an OpenRouter übermittelt; die Anfragen stellt die App. Zur Auswahl stehen GPT-6 Luna
(OpenAI), Mistral Large 4 (Mistral AI) und Claude Sonnet 5.5 (Anthropic). Welcher Anbieter (z. B. der Modellhersteller
selbst oder ein Cloud-Anbieter) eine Anfrage bearbeitet, wählt OpenRouter. In dieser Version ist die Auswahl **nicht**
auf Anbieter beschränkt, die Inhalte nicht speichern; je nach Anbieter können Ein- und Ausgaben dort für eine gewisse
Zeit gespeichert werden (z. B. zur Missbrauchserkennung). Nach eigenen Angaben speichert OpenRouter keine Inhalte,
aber Metadaten der Anfragen (z. B. Tokenanzahl, Kosten, Dauer) und prüft Anfragen automatisiert auf Darstellungen
sexuellen Kindesmissbrauchs. Den Ort der Verarbeitung kann ich nicht garantieren; Daten werden insbesondere in die
USA und möglicherweise in weitere Länder außerhalb der EU übermittelt.

**Drittlandübermittlung:** Für OpenRouter ist mir keine Zertifizierung nach dem EU-US Data Privacy Framework bekannt.
OpenRouter bezieht in seine [Nutzungsbedingungen](https://openrouter.ai/terms) ein
[Data Processing Agreement](https://openrouter.ai/data-processing-agreement) mit EU-Standardvertragsklauseln ein.
Bei Übermittlungen in Drittländer besteht das Risiko, dass Behörden dort auf die Daten zugreifen und Ihre Rechte
schwerer durchsetzbar sind. Geben Sie deshalb bitte **keine vertraulichen oder sensiblen Informationen** ein.

**Rechtsgrundlage:** Art. 6 Abs. 1 lit. b DSGVO (Bereitstellung der von Ihnen angeforderten Funktion) bzw. Art. 6
Abs. 1 lit. f DSGVO. Weitere Informationen: [Datenschutzerklärung von OpenRouter](https://openrouter.ai/privacy).

**Stellenanzeige per Link:** Wenn Sie einen Link zu einer Stellenanzeige bei Greenhouse, Lever oder Ashby einfügen,
ruft die App genau diese Anzeige von der Plattform ab (bei Greenhouse und Lever über deren öffentliche
Job-Board-Schnittstellen). Die Plattform sieht dabei die Adresse der Streamlit-Cloud-Server, nicht Ihre, und erhält
außer der Adresse der Anzeige keine Daten über Sie. Anzeigen auf anderen Websites werden nicht abgerufen; deren
Beschreibung können Sie stattdessen einfügen.

## 5. Nutzungszähler zur Kostenbegrenzung

Damit die Kosten der KI-Anfragen begrenzt bleiben, zählt die App die Kosten pro Besucher und Tag in einer kleinen
Datenbankdatei (SQLite) auf dem Server, auf dem die App bei Streamlit Community Cloud läuft (siehe Abschnitt 3); ein
gesonderter Datenbankdienst wird nicht genutzt. Gespeichert wird nur ein pseudonymer Schlüssel (HMAC-Hash der
IP-Adresse mit geheimem Schlüssel; die IP-Adresse selbst wird nicht gespeichert) zusammen mit dem Datum, die
Kostensumme, ob ein Zugangscode freigeschaltet wurde, die Zahl falscher Codes und eine kurzlebige Sperre gegen
parallele Anfragen, aber keine Interviewinhalte und kein Lebenslauf. Die Einträge laufen am Ende des Tages (UTC) plus
einer Stunde ab und werden dann gelöscht; bei einem Neustart der App kann die Datei auch früher zurückgesetzt werden.

**Rechtsgrundlage:** Art. 6 Abs. 1 lit. f DSGVO (Schutz vor Missbrauch und unbegrenzten Kosten).

## 6. Was die App sonst speichert

- **Sitzungsdaten:** Ihre Eingaben, der Lebenslauf, Fragen, Antworten und Ergebnisse liegen nur im Arbeitsspeicher
  der laufenden Sitzung. Sie verschwinden, wenn Sie die Sitzung schließen bzw. sie abläuft, oder sofort über
  „Meine Daten löschen“ am Seitenende. Das PDF mit den Ergebnissen wird nur für Ihren Download erzeugt.
- **Technische Protokolle der App** enthalten nur Ereignisse wie Fehlertypen, keine Inhalte. Sie sind für mich in
  der Verwaltung von Streamlit Community Cloud einsehbar.
- **Im Browser:** ein technisch notwendiges Cookie (`_streamlit_xsrf`) zum Schutz von Datei-Uploads und technische
  Einstellungen der Oberfläche im lokalen Speicher (§ 25 Abs. 2 Nr. 2 TDDDG); zu Cookies der Plattform siehe
  Abschnitt 3.

## 7. Lebenslauf (optional)

Das Hochladen eines Lebenslaufs ist freiwillig. Erst nach Ihrer ausdrücklichen Einwilligung (Häkchen über dem
Upload-Feld) wird die PDF-Datei an die App übertragen, ihr Text gelesen und zur Analyse wie in Abschnitt 4
beschrieben an OpenRouter und einen Anbieter des gewählten Modells übermittelt. Die App speichert die Datei nicht.

**Rechtsgrundlage:** Ihre Einwilligung (Art. 6 Abs. 1 lit. a DSGVO; soweit der Lebenslauf besondere Kategorien
personenbezogener Daten enthält, z. B. Gesundheitsangaben, Art. 9 Abs. 2 lit. a DSGVO). Sie können die Einwilligung
jederzeit widerrufen, indem Sie das Häkchen entfernen: Die App bricht die weitere Verarbeitung ab und entfernt den
Lebenslauf und das Profil aus der Sitzung. Die Rechtmäßigkeit der bis dahin erfolgten Verarbeitung bleibt unberührt.

**Bitte entfernen Sie vor dem Hochladen alles, was nicht nötig ist** (Anschrift, Telefonnummer, Geburtsdatum, Foto,
Angaben zu Gesundheit, Religion o. Ä.), oder verwenden Sie einen fiktiven bzw. anonymisierten Lebenslauf. Die App
bietet dafür einen erfundenen Demo-Lebenslauf an.

## 8. Ausgaben der KI, automatisierte Entscheidungen

Fragen, Punktzahlen, Bewertungen und Empfehlungen werden automatisiert von KI-Modellen erzeugt. Sie dienen nur Ihrer
eigenen Übung, haben keine rechtliche oder ähnlich erhebliche Wirkung und werden an niemanden weitergegeben. Eine
automatisierte Entscheidung im Sinne von Art. 22 DSGVO findet nicht statt.

## 9. Kontakt per E-Mail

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

## 10. Verschlüsselung

Die App ist über HTTPS erreichbar; auch die Verbindung zu OpenRouter ist TLS-verschlüsselt.

## 11. Ihre Rechte

Sie haben das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung (Art. 18),
Datenübertragbarkeit (Art. 20) und **Widerspruch** gegen Verarbeitungen nach Art. 6 Abs. 1 lit. f DSGVO (Art. 21)
sowie das Recht, eine Einwilligung jederzeit zu widerrufen (Art. 7 Abs. 3). Eine formlose E-Mail an
[kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev) genügt. Da die App keine Inhalte speichert und die
Nutzungszähler nur pseudonym und kurzzeitig vorliegen, kann ich Sie dort in der Regel nicht wiedererkennen. Für die
Daten, die Snowflake als Plattformbetreiber verarbeitet, wenden Sie sich bitte auch an Snowflake.

Sie können sich bei einer Datenschutz-Aufsichtsbehörde beschweren (Art. 77 DSGVO), z. B. bei der Berliner
Beauftragten für Datenschutz und Informationsfreiheit, Alt-Moabit 59–61, 10555 Berlin,
[www.datenschutz-berlin.de](https://www.datenschutz-berlin.de/).

## 12. Pflicht zur Bereitstellung

Sie sind nicht verpflichtet, Daten bereitzustellen. Ohne die Inhalte aus Abschnitt 4 können die KI-Funktionen nicht
genutzt werden; ohne Lebenslauf funktioniert die App vollständig, nur ohne Fragen zum Lebenslauf.

Siehe auch: [Nutzungsbedingungen](?page=terms&lang=de) · [Impressum](https://lozhkin.dev/de/impressum/)
