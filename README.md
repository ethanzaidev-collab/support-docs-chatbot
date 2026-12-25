# Support Docs Chatbot

A support chatbot that answers only from a company's own help articles, shows where every sentence came from, and passes the question to a person when the articles do not cover it.

> *This is a personal demo project on synthetic data.* Rosterwren, the company whose help center it uses, is invented, and so is every price, policy and address in it.

**Work in progress.** The offline skeleton runs end to end. Not built yet: detection of contradicting articles, the admin pages, the agent view in the browser, rate limits, and the accuracy measurements. No accuracy figure is given here because none has been measured.

## Run it

Needs Python 3.11 or newer. No API key.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m supportbot
```

Open <http://127.0.0.1:8211>: a stand-in for a client's website, with the chat window added by one script tag. The chat itself is served from port 8210.

- The first start downloads a small search model (`BAAI/bge-small-en-v1.5`, 67 MB) from Hugging Face. `EMBEDDER=none python -m supportbot` skips it and searches by keywords only.
- Without a key the app runs in **offline demo mode**: a stand-in picks sentences out of the articles that were found. It is not a model, and it cannot rephrase or combine. The search, the checks, the access rules and the tickets are the real ones.
- To use a model, copy `.env.example` to `.env` and add an Anthropic or OpenAI key.

## How it works

```
question ──► rewritten to stand alone ──► search, limited to what this person may see ──► model
                                          (BM25 + vectors, merged and reranked)            │
                                                                                           ▼
             answer with numbered sources ◄── every sentence checked against its passages: JSON
             question back, or a ticket        the source exists, each figure is in it,
             for a person                      no address that is not in it
```

A sentence that fails a check is withdrawn as a whole. If the opening sentence fails, there is no answer, and the customer is offered a person instead.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

They need no key, no download and no network. With `SUPPORTBOT_TEST_PG_DSN` set, everything that touches storage runs a second time on PostgreSQL with pgvector.

## Known limits

- An outdated article can still win over the current one. A test marks this as an expected failure until conflict detection is in.
- The screen for instructions planted in articles knows a list of shapes. An order in unusual words gets through it; the checks on the finished answer are the second line, and they cover figures and addresses, not every possible claim.
- The Anthropic and OpenAI connections are written from the official documentation and tested against the installed SDKs' own signatures. They have not been run against a live account.

## License

MIT
