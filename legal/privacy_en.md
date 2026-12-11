# Privacy notice – InterviewApp (interview.lozhkin.dev)

As of December 2026 · This is a translation; the [German version](?page=privacy&lang=de) is binding. It applies to the
self-hosted version at **interview.lozhkin.dev**. The learning version on Streamlit Community Cloud has its own
privacy notice (linked in that app).

## 1. Controller

Kostiantyn Lozhkin, Berlin, Germany · Email: [kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev) ·
full postal address: [legal notice](https://lozhkin.dev/legal-notice/). No data protection officer is appointed.

## 2. What this is about

InterviewApp is a non-commercial, experimental learning project created during my
studies. You can
use it to practise job interviews: the app uses AI models to generate questions, grade your answers and give advice.
**You are interacting with an AI system.** Its results can be wrong and are not a professional assessment; the app is
not meant for hiring decisions.

There is no user account, no advertising and no tracking. What you enter is **not** stored on the server – not on
disk, not in a database and not in log files (see section 6).

## 3. Hosting

The app runs in a Docker container on a virtual server of Contabo GmbH, Aschauer Straße 32a, 81549 München, Germany;
server location: European Union. Contabo processes data on my behalf under a data processing agreement (Art. 28 GDPR).
The nginx web server accepts the connections (HTTPS) and forwards them to the app.

## 4. Server log files

For every request nginx stores the IP address, date and time, host name and path including parameters, status code
and size, referrer and user agent. The app transmits your input over a WebSocket connection, so it does **not**
appear in these logs.

**Purpose:** delivering the app, stability and security of the server (e.g. fending off attacks and abuse), error
analysis. For this the logs are analysed automatically on the same server (GoAccess: overview of requests, crawlers
and suspicious requests; only the report on suspicious requests shows full IP addresses). Requests to this app are
not imported into the portfolio's audience measurement (Matomo). **Legal basis:** Art. 6(1)(f) GDPR (secure
operation). **Retention:** 7 days, then deleted automatically.

## 5. Using the app and transfer to AI providers

When you use the AI features, the content they need is sent to **OpenRouter, Inc.**, 169 Madison Avenue, New York,
NY 10016, USA, and forwarded from there to the provider of the chosen AI model:

- the job title and job description you enter,
- the interview questions, your answers and their evaluations (for grading and the summary),
- if you upload a CV: its text and the profile created from it (section 7),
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

## 6. What the app itself stores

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
  settings of the interface in local storage (Section 25(2) no. 2 TDDDG). Streamlit's usage statistics are turned off.

**Job posting links:** if you paste a link to a job posting on Greenhouse, Lever or Ashby, the server retrieves
this one posting from the platform (Greenhouse and Lever via their public job board interfaces). The platform sees
the server's IP address, not yours, and receives no data about you apart from the posting address. The posting text
then goes to the AI model like a description you typed (section 5). Postings on other sites are not retrieved; you
can paste their description instead.

## 7. CV (optional)

Uploading a CV is voluntary. Only after your explicit consent (checkbox above the upload field) is the text read
from the PDF on the server and sent for analysis to OpenRouter and the provider of the chosen model as described in
section 5. The file itself is not stored.

**Legal basis:** your consent (Art. 6(1)(a) GDPR; where the CV contains special categories of personal data, e.g.
health data, Art. 9(2)(a) GDPR). You can withdraw your consent at any time by unticking the checkbox: the app stops
further processing and removes the CV and the profile from the session. Processing carried out before the withdrawal
remains lawful.

**Please remove everything that isn't needed before uploading** (address, phone number, date of birth, photo,
information on health, religion etc.), or use a fictional or anonymised CV. The app offers a made-up demo CV for this.

## 8. AI output, automated decisions

Questions, scores, evaluations and recommendations are generated automatically by AI models. They are only for your
own practice, have no legal or similarly significant effect and are not shared with anyone. No automated decision
within the meaning of Art. 22 GDPR takes place.

## 9. Encryption

The app is only available over HTTPS; the connection to OpenRouter is TLS-encrypted as well.

## 10. Your rights

You have the right of access (Art. 15), rectification (Art. 16), erasure (Art. 17), restriction (Art. 18), data
portability (Art. 20) and to **object** to processing based on Art. 6(1)(f) GDPR (Art. 21), and you can withdraw
consent at any time (Art. 7(3)). An informal email to [kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev) is
enough. As the app stores no content and the usage counters are pseudonymous and short-lived, I usually cannot
identify you in them.

You can lodge a complaint with a data protection supervisory authority (Art. 77 GDPR), e.g. the Berlin Commissioner
for Data Protection and Freedom of Information, Alt-Moabit 59–61, 10555 Berlin,
[www.datenschutz-berlin.de](https://www.datenschutz-berlin.de/).

## 11. Obligation to provide data

You are not obliged to provide any data. Without the content listed in section 5 the AI features cannot be used;
without a CV the app works fully, just without questions about the CV.

See also: [Legal notice](https://lozhkin.dev/legal-notice/)
