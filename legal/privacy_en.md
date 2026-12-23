# Privacy notice – InterviewApp (interview.lozhkin.dev)

As of December 2026 · This is a translation; the [German version](?page=privacy&lang=de) is binding. It applies to the
self-hosted version at **interview.lozhkin.dev**. The learning version on Streamlit Community Cloud has its own
privacy notice (linked in that app).

## 1. Controller

Kostiantyn Lozhkin, Berlin, Germany · Email: [kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev)

The full postal address is in the [legal notice](https://lozhkin.dev/legal-notice/) (name, postal code, city and
country; street and house number via "Show full postal address"). No data protection officer has been appointed
(not required).

## 2. What this is about

InterviewApp is a non-commercial, experimental learning project created during my
studies. You can
use it to practise job interviews: the app uses AI models to generate questions, grade your answers and give advice.
**You are interacting with an AI system.** Its results can be wrong and are not a professional assessment; the app is
not meant for hiring decisions.

There is no user account, no advertising, no tracking script and no analytics cookies; the only third-party script is
Cloudflare's bot check (section 6). Reach is measured only on the server, from the log files (section 5). What you enter
is **not** stored on the server – not on disk, not in a database and not in log files (see section 7).

## 3. Hosting

The app runs in a Docker container on a virtual server of Contabo GmbH, Aschauer Straße 32a, 81549 München, Germany;
server location: European Union. Contabo processes data on my behalf under a data processing agreement (Art. 28 GDPR).
The nginx web server accepts the connections (HTTPS) and forwards them to the app.

## 4. Server log files

For every request nginx stores the IP address, date and time, host name and path including parameters, status code
and size, referrer and user agent. If an error occurs, the server also records an error message with the IP address
and the requested address (error log). The app transmits your input over a WebSocket connection, so it does **not**
appear in these logs.

**Purpose:** delivering the app, stability and security of the server (e.g. fending off attacks and abuse), error
analysis. For this the logs are analysed automatically on the same server (overview of requests, crawlers and
suspicious requests; the overviews show truncated IP addresses, only the report on suspicious requests contains full
IP addresses). IP addresses that repeatedly request typical attack targets (e.g. non-existent login or configuration
pages) are blocked automatically for at most 24 hours.

**Legal basis:** Art. 6(1)(f) GDPR; my legitimate interest is the secure and error-free operation of the app.
**Retention:** the log files are rotated daily and deleted automatically after at most 8 days; the overviews are
rebuilt every hour from the log files that still exist. Blocks are recorded with the IP address in a separate log,
which is deleted after at most 5 weeks.

**Access by country:** requests from certain countries are not answered. For this, the server looks up the country
of the requesting IP address in a database stored on the server (DB-IP Lite) for each request; the country is not
stored, and no data is passed to third parties. Legal basis: Art. 6(1)(f) GDPR; my legitimate interest is deciding
in which countries I offer the app.

## 5. Audience measurement (server-side, without cookies)

To learn how often the app is used, I analyse the server log files with the open-source software Matomo, which I
run myself on the same server. In detail:

- For the audience measurement, nothing is stored on or read from your device: no cookies, no tracking script. Only
  requests your browser sends anyway are analysed, and only three kinds of them: loading the app, opening this
  privacy notice and downloading the results PDF (time, requested address including parameters, referrer without its
  parameters, user agent).
- What you do in the app – your input, CV, questions, answers, results – goes over the WebSocket connection and is
  **not** measured.
- The IP address is truncated **before** it enters Matomo (IPv4: last byte removed, IPv6: to the first 48 bits).
  Matomo stores at most the first two bytes of an IPv4 address or the first 48 bits of an IPv6 address.
- Matomo groups requests into visits by the truncated IP address and the user agent. The data is therefore
  **pseudonymised, not anonymised**: your name and your full IP address are not stored, but together with time, user
  agent and the pages viewed, the visit data can still be personal data.
- Country, region and city are roughly derived from the truncated IP address using a database stored on the server
  (DB-IP Lite); no data is passed to third parties.
- No user profiles are built across websites.

**Legal basis:** Art. 6(1)(f) GDPR. My legitimate interest is understanding the reach and use of my learning project
and improving it.

**Retention:** individual visit data is deleted after 180 days; the deletion job runs at least every 7 days. After
that only aggregated statistics remain (e.g. page views per day), which do not relate to individual visits. Daily
backups on the same server are deleted after 14 days, so individual visit data exists for at most about 201 days in
total.

**Objection:** you can object to the audience measurement at any time (Art. 21 GDPR), e.g. by email. As I cannot
identify visitors (Art. 11 GDPR), I can only implement your objection if you tell me how to recognise your requests
(e.g. IP address and time period).

## 6. Using the app and transfer to AI providers

When you use the AI features, the content they need is sent to **OpenRouter, Inc.**, 169 Madison Avenue, New York,
NY 10016, USA, and forwarded from there to the provider of the chosen AI model:

- the job title and job description you enter,
- the interview questions, your answers and their evaluations (for grading and the summary),
- if you upload a CV: its text and the profile created from it (section 8),
- the chosen language and interview settings.

Your IP address is **not** sent to OpenRouter; the server makes the requests. Depending on the chosen model, these
providers process the content (configuration as of December 2026):

| Model | Provider (via OpenRouter) |
|---|---|
| GPT-6 Luna (OpenAI) | Microsoft Azure |
| Claude Haiku 5.5 (Anthropic) | Google Cloud Vertex AI or Amazon Bedrock |
| Mistral Small 4 (Mistral AI) | Mistral AI (France) |

The app asks OpenRouter only for endpoints that, according to OpenRouter, do not store inputs and outputs
("zero data retention") and do not use them for training (`zdr: true`, `data_collection: deny`); there is no
fallback to other providers. According to OpenRouter, it stores no content but metadata of the requests (e.g. token
counts, cost, duration), and it screens requests automatically for child sexual abuse material; content flagged as
such may be retained for that purpose. I cannot guarantee where OpenRouter and the model providers process the data;
in particular, data is transferred to the USA and possibly to other countries outside the EU.

**Transfers to third countries:** I am not aware of a certification of OpenRouter under the EU-US Data Privacy
Framework. OpenRouter incorporates a [data processing agreement](https://openrouter.ai/data-processing-agreement) with
EU standard contractual clauses into its [terms of service](https://openrouter.ai/terms). Transfers to third countries
carry the risk that authorities there access the data and that your rights are harder to enforce. Therefore please
**do not enter confidential or sensitive information**.

**Legal basis:** Art. 6(1)(b) GDPR (providing the function you requested) or Art. 6(1)(f) GDPR. More information:
[OpenRouter's privacy policy](https://openrouter.ai/privacy).

### Bot check (Cloudflare Turnstile)

When you open the start page, it runs Cloudflare Turnstile, a service of **Cloudflare, Inc.**, 101 Townsend St.,
San Francisco, CA 94107, USA, which checks that the app is used by a person and not by an automated program; the AI
features can only be used once this check is passed (once per session; the privacy and terms pages don't load it). It
protects the paid AI requests against automated abuse.

**What is processed:** your browser loads a script from Cloudflare (`challenges.cloudflare.com`) and runs the check
there. According to Cloudflare's [Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/),
Turnstile processes signals from your browser such as your IP address, the TLS fingerprint and the user agent, together
with the app's site key and address; it does not read what you enter on the page. To confirm the result, the app sends
Cloudflare only the check's one-time token and your IP address – never your input, CV, questions or answers. The app
remembers only in the running session that the check was passed.

**In your browser:** Turnstile stores an entry (`cf.turnstile.u`) in your browser's local storage for Cloudflare's
domain. The app does not use Cloudflare's cookie-based pre-clearance.

**Cloudflare's role:** according to the Turnstile Privacy Addendum, Cloudflare processes the signals for the bot check
as a processor on my behalf. Cloudflare also uses them as an independent controller to improve Turnstile's bot
detection, based on its own legitimate interests; Cloudflare is responsible for that processing, and you can contact its
data protection officer at [dpo@cloudflare.com](mailto:dpo@cloudflare.com).

**Transfer to the USA:** Cloudflare may process the data in the USA. Cloudflare states that it is certified under the
EU-US Data Privacy Framework; transfers are then based on the European Commission's adequacy decision (Art. 45 GDPR).
Where that does not apply, Cloudflare relies on the EU standard contractual clauses (Art. 46(2)(c) GDPR).

**Legal basis:** Art. 6(1)(f) GDPR; my legitimate interest is protecting the app and its limited budget against
automated abuse. Storing the entry in your browser and reading the signals from it is strictly necessary to provide the
AI features you request, which are only available after the check (Section 25(2) no. 2 TDDDG). More information:
[Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/),
[Cloudflare's privacy policy](https://www.cloudflare.com/privacypolicy/).

## 7. What the app itself stores

- **Session data:** your input, the CV, questions, answers and results are kept only in the memory of the running
  session. They are gone when you close the session or it expires, or immediately via "Clear my data" at the bottom
  of the page. The results PDF is generated only for your download.
- **Usage counters to limit costs:** to keep the cost of AI requests bounded, the app counts the cost per visitor and
  day in a MariaDB database on the same server. It stores only a pseudonymous key (HMAC hash of IP address and date
  with a secret key; the IP address itself is not stored), the cost total, whether an access code was unlocked, the
  number of wrong codes and a short-lived lock against parallel requests. Entries are deleted after 2 days at most.
  **Legal basis:** Art. 6(1)(f) GDPR (protection against abuse and unlimited costs).
- **The app's technical logs** contain only events such as error types, no content.
- **In your browser:** a strictly necessary cookie (`_streamlit_xsrf`) that protects file uploads, and technical
  settings of the interface in local storage (Section 25(2) no. 2 TDDDG); for what Cloudflare Turnstile may store
  for the bot check, see section 6. Streamlit's usage statistics are turned off.

**Job posting links:** if you paste a link to a job posting on Greenhouse, Lever or Ashby, the server retrieves
this one posting from the platform (Greenhouse and Lever via their public job board interfaces). The platform sees
the server's IP address, not yours, and receives no data about you apart from the posting address. The posting text
then goes to the AI model like a description you typed (section 6). Postings on other sites are not retrieved; you
can paste their description instead.

## 8. CV (optional)

Uploading a CV is voluntary. Only after your explicit consent (checkbox above the upload field) is the text read
from the PDF on the server and sent for analysis to OpenRouter and the provider of the chosen model as described in
section 6. The file itself is not stored.

**Legal basis:** your consent (Art. 6(1)(a) GDPR; where the CV contains special categories of personal data, e.g.
health data, Art. 9(2)(a) GDPR). You can withdraw your consent at any time by unticking the checkbox: the app stops
further processing and removes the CV and the profile from the session. Processing carried out before the withdrawal
remains lawful.

**Please remove everything that isn't needed before uploading** (address, phone number, date of birth, photo,
information on health, religion etc.), or use a fictional or anonymised CV. The app offers a made-up demo CV for this.

## 9. AI output, automated decisions

Questions, scores, evaluations and recommendations are generated automatically by AI models. They are only for your
own practice, have no legal or similarly significant effect and are not shared with anyone. No automated decision
within the meaning of Art. 22 GDPR takes place.

## 10. Contact by email

If you send me an email, I process your address and the content of your message to reply. **Legal basis:**
Art. 6(1)(f) GDPR (answering enquiries), or Art. 6(1)(b) GDPR where it concerns a prospective employment or
contract. Messages are deleted when they are no longer needed and no statutory retention obligations apply.

Emails are stored and transmitted with Zoho Mail. Since 22 December 2026 the mailbox has been in Zoho's EU data
centre (according to Zoho in Amsterdam, Netherlands, with a secondary site in Dublin, Ireland), which Zoho operates
through Zoho Corporation B.V., Beneluxlaan 4B, 3527 HT Utrecht, Netherlands. Storage in the EU does not rule out every
transfer outside the EU: according to Zoho, other companies of the Zoho group, in particular Zoho Corporation Pvt. Ltd.
in India, act as sub-processors for the EU data centre and may access the data, for example for support and
troubleshooting. There is no adequacy decision of the European Commission for India, and I currently have no agreement
with Zoho containing safeguards under Art. 46 GDPR (such as standard contractual clauses) for such access.

## 11. Encryption

The app is only available over HTTPS; the connections to OpenRouter and Cloudflare are TLS-encrypted as well.

## 12. Your rights

You have the right of access (Art. 15), rectification (Art. 16), erasure (Art. 17), restriction (Art. 18), data
portability (Art. 20) and to **object** to processing based on Art. 6(1)(f) GDPR (Art. 21), and you can withdraw
consent at any time (Art. 7(3)). An informal email to [kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev) is
enough. As the app stores no content and the usage counters and visit data are pseudonymous, I usually cannot
identify you in them.

You can lodge a complaint with a data protection supervisory authority (Art. 77 GDPR), e.g. the Berlin Commissioner
for Data Protection and Freedom of Information, Alt-Moabit 59–61, 10555 Berlin,
[www.datenschutz-berlin.de](https://www.datenschutz-berlin.de/).

## 13. Obligation to provide data

You are not obliged to provide any data. Without the data listed in section 4 the app cannot be delivered; without
the content listed in section 6 the AI features cannot be used; without a CV the app works fully, just without
questions about the CV.

See also: [Terms of use](?page=terms&lang=en) · [Legal notice](https://lozhkin.dev/legal-notice/)
