# Privacy notice – InterviewApp (interview-kml.streamlit.app)

As of December 2026 · This is a translation; the [German version](?page=privacy&lang=de) is binding. It applies to the
version on **Streamlit Community Cloud** (interview-kml.streamlit.app). The self-hosted version at
interview.lozhkin.dev has its own privacy notice (linked in that app).

## 1. Controller

Kostiantyn Lozhkin, Berlin, Germany · Email: [kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev)

The full postal address is in the [legal notice](https://lozhkin.dev/legal-notice/) (name, postal code, city and
country; street and house number via "Show full postal address"). No data protection officer has been appointed
(not required).

## 2. What this is

InterviewApp is a non-commercial, experimental learning project created during my
studies. It lets
you practise job interviews: using AI models, the app generates questions, scores your answers and gives advice.
**You are interacting with an AI system.** Its results can be wrong and are not a professional assessment; the app is
not meant for hiring decisions.

There is no user account and no advertising. The app itself does not store your input permanently (section 6).

## 3. Hosting: Streamlit Community Cloud

The app runs on **Streamlit Community Cloud**, a free service of Snowflake Inc., USA. Snowflake serves the app and in
doing so processes your browser's connection data (including IP address, time, requested address, browser details) and
the content exchanged between your browser and the app. According to Snowflake, it also collects usage data about the
platform and may use its own cookies or similar technologies for this; I have no influence on that.

I use the service under the standard terms of Streamlit Community Cloud; I have not concluded a separate data
processing agreement with Snowflake, and I can neither choose nor verify where the data is processed. You should
assume that data is processed in the USA. Details: [Snowflake/Streamlit privacy notice](https://streamlit.io/privacy-policy).

**Legal basis:** Art. 6(1)(f) GDPR (providing a learning project free of charge).

## 4. Using the app and transfer to AI providers

When you use the AI features, the content they need is sent to **OpenRouter, Inc.**, 169 Madison Avenue, New York,
NY 10016, USA, and forwarded from there to a provider of the chosen AI model:

- the job title and job description you enter, or the text of a linked job posting,
- the interview questions, your answers and the evaluations (for scoring and the summary),
- if you upload a CV: its text and the profile created from it (section 7),
- the chosen language and interview settings.

Your IP address is **not** sent to OpenRouter; the app makes the requests. The models offered are GPT-6 Luna (OpenAI),
Mistral Large 4 (Mistral AI) and Claude Sonnet 5.5 (Anthropic). OpenRouter chooses which provider (e.g. the model maker
itself or a cloud provider) handles a request. In this version that choice is **not** restricted to providers that
don't store content; depending on the provider, inputs and outputs may be kept there for a while (e.g. for abuse
detection). According to OpenRouter, it stores no content but does store request metadata (e.g. token counts, cost,
duration) and automatically screens requests for child sexual abuse material. I cannot guarantee where the data is
processed; in particular, data is transferred to the USA and possibly to other countries outside the EU.

**Transfers to third countries:** I am not aware of an EU-US Data Privacy Framework certification of OpenRouter.
OpenRouter incorporates a [Data Processing Agreement](https://openrouter.ai/data-processing-agreement) with EU Standard
Contractual Clauses into its [terms](https://openrouter.ai/terms). With transfers to third countries there is a risk
that authorities there access the data and that your rights are harder to enforce. Please **do not enter confidential
or sensitive information**.

**Legal basis:** Art. 6(1)(b) GDPR (providing the feature you requested) or Art. 6(1)(f) GDPR. More:
[OpenRouter's privacy policy](https://openrouter.ai/privacy).

**Job posting by link:** if you paste a link to a job posting on Greenhouse, Lever or Ashby, the app retrieves this
one posting from the platform (Greenhouse and Lever via their public job board interfaces). The platform sees the
address of the Streamlit Cloud servers, not yours, and receives no data about you apart from the posting address.
Postings on other sites are not retrieved; you can paste their description instead.

## 5. Usage counters for cost control

To keep the cost of AI requests limited, the app counts the cost per visitor and day in a small database file (SQLite)
on the server that runs the app at Streamlit Community Cloud (see section 3); no separate database service is used. It
stores only a pseudonymous key (HMAC hash of the IP address with a secret key; the IP address itself is not stored)
together with the date, the cost total, whether an access code was unlocked, the number of wrong codes and a
short-lived lock against parallel requests, but no interview content and no CV. The entries expire at the end of the
day (UTC) plus one hour and are then deleted; the file may also be reset earlier when the app restarts.

**Legal basis:** Art. 6(1)(f) GDPR (protection against abuse and unlimited cost).

## 6. What else the app stores

- **Session data:** your input, the CV, questions, answers and results are kept only in the memory of the running
  session. They disappear when you close the session or it expires, or immediately via "Clear my data" at the bottom of
  the page. The results PDF is generated only for your download.
- **The app's technical logs** contain only events such as error types, no content. I can see them in the Streamlit
  Community Cloud administration.
- **In your browser:** a strictly necessary cookie (`_streamlit_xsrf`) that protects file uploads and technical UI
  settings in local storage (Section 25(2) No. 2 TDDDG); for the platform's cookies see section 3.

## 7. CV (optional)

Uploading a CV is voluntary. Only after your explicit consent (the checkbox above the upload field) is the PDF sent to
the app, its text read and sent for analysis to OpenRouter and a provider of the chosen model as described in section
4. The app does not store the file.

**Legal basis:** your consent (Art. 6(1)(a) GDPR; where the CV contains special categories of personal data, e.g.
health information, Art. 9(2)(a) GDPR). You can withdraw your consent at any time by unticking the checkbox: the app
stops further processing and removes the CV and the profile from the session. Processing carried out before the
withdrawal remains lawful.

**Before uploading, please remove everything that isn't needed** (address, phone number, date of birth, photo,
information about health, religion etc.), or use a fictional or anonymised CV. The app offers a made-up demo CV for
this.

## 8. AI output, automated decisions

Questions, scores, evaluations and recommendations are generated automatically by AI models. They are only for your
own practice, have no legal or similarly significant effect and are not shared with anyone. No automated decision
within the meaning of Art. 22 GDPR takes place.

## 9. Contact by email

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

## 10. Encryption

The app is served over HTTPS; the connection to OpenRouter is TLS-encrypted too.

## 11. Your rights

You have the right of access (Art. 15), rectification (Art. 16), erasure (Art. 17), restriction (Art. 18), data
portability (Art. 20) and to **object** to processing based on Art. 6(1)(f) GDPR (Art. 21), and the right to withdraw
consent at any time (Art. 7(3)). An informal email to [kostiantyn@lozhkin.dev](mailto:kostiantyn@lozhkin.dev) is
enough. As the app stores no content and the usage counters are pseudonymous and short-lived, I usually cannot
recognise you there. For data that Snowflake processes as the platform operator, please also contact Snowflake.

You can lodge a complaint with a data protection supervisory authority (Art. 77 GDPR), e.g. the Berlin Commissioner for
Data Protection and Freedom of Information, Alt-Moabit 59–61, 10555 Berlin,
[www.datenschutz-berlin.de](https://www.datenschutz-berlin.de/).

## 12. Obligation to provide data

You are not obliged to provide any data. Without the content in section 4 the AI features cannot be used; without a CV
the app works fully, only without questions about the CV.

See also: [Terms of use](?page=terms&lang=en) · [Legal notice](https://lozhkin.dev/legal-notice/)
