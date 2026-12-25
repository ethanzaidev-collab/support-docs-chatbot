# Support Docs Chatbot

A support chatbot that answers only from a company's own help articles, shows where every sentence came from, and passes the question to a person when the articles do not cover it.

> *This is a personal demo project on synthetic data.* Rosterwren, the company whose help center it uses, is invented, and so is every price, policy and address in it.

**Work in progress.** The features below work and are tested. How accurate the answers of a real model are has not been measured yet, so no accuracy figure is given here.

## What it does

- **Answers with sources.** Every sentence carries the number of the passage it rests on. A click opens the article next to the chat, with the words marked.
- **Checks before it speaks.** Code compares each sentence with its passages. A figure, date or address that is not there, or a sentence that turns its source round, is withdrawn as a whole.
- **Says when it doesn't know.** A question the articles do not cover gets "I won't guess" and an offer to pass it on. A vague question is asked back once.
- **Follows a conversation.** "And for annual plans?" is searched as a full question.
- **Notices articles that contradict each other.** The newer one is followed, the customer is told about the older one, and the pair is listed for the people who look after the articles.
- **Keeps internal notes internal.** Customers and agents ask the same bot. The audience is applied where passages are read, not in the prompt.
- **Hands over properly.** A ticket holds the question, what was tried and which articles were shown. It can go to a signed webhook or to Zendesk.
- **Shows what to write next.** Unanswered questions are grouped by subject, with a button to start the missing article. An edit reaches the next answer.
- **Goes on a website with one script tag.** `<script src="https://help.shop.example/widget.js" async></script>`

## Run it

Needs Python 3.11 or newer. No API key.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m supportbot
```

- <http://127.0.0.1:8211> is a stand-in for a client's website, with the chat window on it.
- <http://127.0.0.1:8210/desk> are the staff pages. The app prints two access tokens at each start, one for an agent and one for an administrator.
- `python scripts/demo_traffic.py` fills the staff pages with invented conversations.

The first start downloads a small search model (`BAAI/bge-small-en-v1.5`, 67 MB) from Hugging Face. `EMBEDDER=none python -m supportbot` skips it and searches by keywords only.

Without a key the app runs in **offline demo mode**: a stand-in picks sentences out of the articles that were found. It is not a model, and it cannot rephrase or combine. The search, the checks, the access rules and the tickets are the real ones. To use a model, copy `.env.example` to `.env` and add an Anthropic or OpenAI key.

## How it works

```
message ──► personal data removed ──► rewritten to stand alone ──► search, limited to what this person may see
                                                                   BM25 with synonyms and typo correction + vectors
                                                                              │
                                                                              ▼
                                                      outdated statements taken out, current ones put in
                                                                              │
                                                                              ▼
answer with numbered sources ◄── each sentence checked against its passages ◄── model, replying in JSON
question back, or a ticket                    │                                   ▲
                                              └── something wrong: one more try, with the reasons
```

| Check on each sentence (`supportbot/verify.py`) | What it stops |
|---|---|
| It cites passages that this search returned | Made-up sources |
| Every amount, date, time, percentage, duration, count and code is in those passages, with its unit | "30 days" where the article says 14, "14 days" where it says 14 business days |
| Every address and link is in those passages | "Send your password to ..." |
| At least half of its words are in those passages, synonyms included | Invented statements |
| It does not deny what the closest statement affirms, or the reverse | "Billing admins can cancel" where the article says they cannot |

If the opening sentence fails twice, there is no answer: what follows leans on it.

These checks are compared with the whole sample help center in the tests. All 713 statements pass with their own source; 702 of them are refused with a random foreign one; of 232 statements turned into their opposite, 222 are refused. They compare words and figures. They do not understand a text, and a wrong sentence made of the right words can pass.

## Contradicting articles

`supportbot/conflicts.py` compares every statement that holds a figure with those of all other articles. In the sample help center five outdated articles were left online on purpose. All five are found, and nothing else is reported.

On 16 pairs of contradicting statements worded differently, written before the detector was first run on them, it found 11. It was not tuned on them afterwards. It sees figures only: articles that contradict each other in words are not found.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

They need no key, no download and no network. With `SUPPORTBOT_TEST_PG_DSN` set, everything that touches storage runs a second time on PostgreSQL with pgvector. `python tests/browser_story.py` (after `pip install -r requirements-browser.txt`) plays the whole demo in a real browser.

## Known limits

- **The answers of a real model have not been evaluated.** The Anthropic and OpenAI connections are written from the official documentation and tested against the installed SDKs' own signatures. They have not been run against a live account.
- **Zendesk** is implemented from its public API reference and tested with recorded messages. It has not been run against a real account.
- **Planted instructions.** The screen for text in articles that orders an AI around knows a list of shapes. An order in unusual words gets through it; the checks on the finished answer are the second line.
- **Personal data** is found by its shape: email addresses, card, account and phone numbers, passwords after the word "password". Names and street addresses in running text are not.
- **Contradictions** are found between figures, not between words, and the newer date wins. If the newer article is the wrong one, the bot follows it until somebody corrects it.
- **Limits are counted in memory**, per process and per address. Several servers behind a load balancer need a shared counter.
- **English only.** Stemming, stop words and the check for opposites are made for English.

## License

MIT. The fonts in `supportbot/static` are Schibsted Grotesk and Source Serif 4, under the SIL Open Font License.
