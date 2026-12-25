# Support Docs Chatbot

[![tests](https://github.com/ethanzaidev-collab/support-docs-chatbot/actions/workflows/tests.yml/badge.svg)](https://github.com/ethanzaidev-collab/support-docs-chatbot/actions/workflows/tests.yml)

A support chatbot that answers only from a company's own help articles, shows where every sentence came from, and passes the question to a person when the articles do not cover it.

> *This is a personal demo project on synthetic data.* Rosterwren, the company whose help center it uses, is invented, and so is every price, policy and address in it.

**114 of 117 new questions went as they should.** The three that did not were two refusals and one question back, not wrong answers. [How that was measured](#results), and [what it does not cover](#known-limits).

## Demo

[![The chat window on a website, with the cited article open next to the answer](docs/images/demo-answer-with-source.jpg)](docs/demo.mp4)

**[Watch the demo (1 min 47 s)](docs/demo.mp4).** A script drives the real app in Chrome: seven questions on a website and on the staff pages, answered live by GPT-6.2 Sol through a ChatGPT plan. Nothing is staged. The only edit is that the seconds spent waiting for the model are cut short. [What it shows, and how it was recorded](docs/demo_video_script.md).

| A change is tried before it is published | What to write next | The measured results |
|---|---|---|
| ![One test would break](docs/images/demo-try-a-change.jpg) | ![Content gaps](docs/images/demo-content-gaps.jpg) | ![Answer quality](docs/images/demo-answer-quality.jpg) |

## What it does

- **Answers with sources.** Every sentence carries the number of the passage it rests on. A click opens the article next to the chat, with the words marked.
- **Checks before it speaks.** Code compares each sentence with its passages. A figure, date or address that is not there, or a sentence that turns its source round, is withdrawn as a whole.
- **Says when it doesn't know.** A question the articles do not cover gets "I won't guess" and an offer to pass it on. A vague question is asked back once.
- **Follows a conversation.** "And for annual plans?" is searched as a full question.
- **Notices articles that contradict each other.** The newer one is followed, the customer is told about the older one, and the pair is listed for the people who look after the articles.
- **Keeps internal notes internal.** Customers and agents ask the same bot. The audience is applied where passages are read, not in the prompt.
- **Hands over properly.** A ticket holds the question, what was tried and which articles were shown. It can go to a signed webhook or to Zendesk.
- **Shows what to write next.** Unanswered questions are grouped by subject, with a button to start the missing article.
- **Tries a change before customers see it.** Editing an article asks your saved tests and the recent questions again, with the new text, and shows the answers before and after. Every version can be brought back.
- **Explains each answer.** Staff see what the search found, which passages were used, which figures were compared and which sentence was left out, and can save the question as a test.
- **Reads the help pages you have**, from a website, Word or PDF. You choose what goes in.
- **Asks whether it helped**, and counts a customer who leaves without a word as neither helped nor lost.
- **Goes on a website with one script tag**, in the colors of that website.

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
| Every address and link is in those passages | Phishing addresses |
| At least half of its words are in those passages, synonyms included | Invented statements |
| It does not deny what the closest statement affirms, or the reverse | "Billing admins can cancel" where the article says they cannot |
| It names the same plan, role or billing period as that statement, and not "before" for "after" | "Starter costs $189", where that is the price of Business |
| It does not ask for a password, a code or card details, whatever the article says | "Send us your password" |

If the opening sentence fails twice, there is no answer: what follows leans on it.

These checks are compared with the whole sample help center in the tests. All 713 statements pass with their own source; 702 of them are refused with a random foreign one; of 232 statements turned into their opposite, 229 are refused. Of 187 sentences of a real model with one word exchanged, 140 are refused. The names that exclude each other, such as the plans, are listed in `content/vocabulary.yml`.

They compare words and figures. They do not understand a text, and a wrong sentence made of the right words can pass. Of 287 correct sentences the model wrote, three were refused. It then gets a second try, and that succeeded each time.

### On a website

```html
<script src="https://help.shop.example/widget.js" async
  data-color="#0b6e4f"
  data-greeting="Hi! Ask about shifts or your bill."
  data-questions="How do I cancel? | Can I trade a shift?"
  data-label="Get help" data-side="right"></script>
```

All attributes are optional. A color on which white text would be hard to read is made darker. `EMBED_ORIGINS` lists the websites that may show the chat. The conversation lives in an iframe, so scripts on the website cannot read it.

### Changing an article

"See what changes" runs the search with the new text, without saving anything. Only questions that would now be answered from other passages go to the model, 20 at most, and each is answered twice: from the articles as they are, and as they would be. The page then lists tests that would break, answers that would change, and contradictions that would start or end. Retiring an article or bringing back an old version works the same way.

A test says what the bot should do with a question (answer, ask back, not answer), which words have to be in the answer and which article it has to rest on. That is compared by code, not judged by a model, so a test costs one answer and gives the same verdict for the same answer.

### Bringing in help pages

A website is read from one address downwards, up to 150 pages, and `robots.txt` is obeyed. Menus and footers are left out, and so is text that a visitor could not see: each piece is listed. Files are taken for internal until somebody says otherwise. Nothing is saved before a person has chosen it.

### Contradicting articles

`supportbot/conflicts.py` compares every statement that holds a figure with those of all other articles. In the sample help center five outdated articles were left online on purpose. All five are found, and nothing else is reported.

On 16 pairs of contradicting statements worded differently, written before the detector was first run on them, it found 11. It was not tuned on them afterwards. It sees figures only: articles that contradict each other in words are not found.

## Safety

What can go wrong with a bot that speaks for a company, and what stands in the way here:

| What can go wrong | What stops it |
|---|---|
| A wrong number, date or price in an answer | Every figure of every sentence is looked up in the passage it cites. A sentence that fails is withdrawn as a whole (`verify.py`). Which thing a figure belongs to is not checked: see Known limits |
| An answer made up from general knowledge | A sentence needs a source from this search and has to share its words. Without one, the bot says that it will not guess |
| An internal note reaches a customer | The audience is applied where passages are read. A customer's question is put to an index that never held the internal text (`viewer.py`, `store.py`, `retrieval.py`) |
| An order to the bot planted in an article or typed into a question | Text that addresses an AI is left out at import and reported. The model is told to treat passages as material. Whatever it writes still has to pass the checks (`screen.py`, `prompts.py`) |
| Text that readers cannot see: hidden by a style sheet, white on white, outside the page | The known ways of hiding are left out and listed, in HTML, Word and PDF (`hidden.py`, `files.py`). This is a list, not a proof: see Known limits |
| Markup from an article or a customer runs in somebody's browser | Pages are built from text only, under a strict Content-Security-Policy, and the chat lives in an iframe of its own (`widget/src/dom.ts`) |
| The bot asks a customer for a password or card details | A sentence that asks for one in the usual words is withdrawn, whatever an article says. It is a list of wordings |
| Personal data in a question | Email addresses, card, account and phone numbers and passwords, in their usual shapes, are removed before the question is searched, sent or stored (`redact.py`) |
| A bill nobody planned for | Limits per address and per day, which also cover trials and tests (`limits.py`) |
| The website reader is used to look into the network the server stands in | Only public addresses, checked again at every redirect, with limits on time, size and number of pages (`crawl.py`) |
| A change to an article breaks answers that were right | The change is tried on saved tests and recent questions first (`drafts.py`) |

### What the security review found

Everything that takes input was tried with hostile input, list by list rather than by impression. What broke is fixed and has a test.

| Tried | Found |
|---|---|
| 215 ways to hide text in an HTML article, 83 of them added by the independent review below. For 208 of them Chrome is the judge of what a person can see; seven, such as black on black, are too faint for a comparison of pictures | 75 got past the first version: style sheets, white on white, text moved off the page. All 215 are now left out, and 96 ordinary styles cost no text (`tests/browser_hidden.py`) |
| Hidden words in PDF and Word files: invisible, white, tiny, transparent or beside the page | In a PDF, words hidden within a line were mistaken for the visible ones next to them, and the other way round. Transparent text and text beside the page were read |
| 100 orders to an AI and 140 honest sentences, written by a model that had not seen the filter | The first filter caught 4, and removed 8 honest sentences such as "You are now signed in". It was rewritten on one half. On the other half it catches 12 of 50 and removes 2 of 70. **Wording is not a defense**, so the planted orders were tested to the end, above |
| 24 strange strings in every field of every route, on both databases | Half a surrogate pair or a NUL gave a server error |
| 4,000 damaged replies of a model | The same, and a crash on deep nesting |
| Several people saving one article at the same moment | A deadlock on PostgreSQL. They now queue: one is saved, the others are told that the article has changed |
| Limits | One address could use up everybody's questions for the day; a request could be of any size; an IPv6 customer could change address at will |
| Article headers | A few nested lists could fill the memory; an order in the title was not looked at |
| Markup in every field, on every page, in Chrome | Nothing ran. Text such as `</body>` was cut out of answers, which is fixed |
| Addresses for the website reader, which must not reach the network the server stands in | IPv6 addresses that stand for private IPv4 ones, such as `64:ff9b::7f00:1`, were let through. Redirects and names are checked again at every step |
| Old conversations | They were deleted at start only, not while the server runs |

A later review looked for what goes wrong around the bot instead of inside it, and tried each suspicion out before anything was changed:

| Tried | Found |
|---|---|
| The database is restarted | On PostgreSQL every thread kept its dead connection, and the app answered with errors until it was restarted too |
| 50 customers wait for the model at once | The health check waited with them. Questions now have threads of their own, 32 at a time |
| The embedding service is down | Every question failed. The search now goes on with keywords |
| A website that sends a byte now and then, or a compressed page nobody asked for | The reader never came back, and the second one arrived as an article full of garbage |
| An article is edited, retired, brought back, and the app restarted | The edit was gone: the older file was read again |
| The model takes the question and never answers | A customer could wait for more than two minutes. If the model stays silent, the bot says so after 20 seconds for a question and 40 for a follow-up, and offers a person. A slow model whose first answer fails a check gets one more call, so the longest wait is about twice that |
| A ticket is still open after 90 days | It was deleted together with its conversation. Open ones now stay until they are solved |
| The text is changed while a trial of it is running | The result of the old text appeared with a button that published the new one, untried |
| 400 requests at once on PostgreSQL | Every thread kept a connection of its own, up to about 70 for one copy of the app; a server allows 100 by default. They now share 10 |
| Trying a change with 120 recent questions | Each question was turned into a vector two to four times, which is a request each with a search model behind an API. Now once, all in one request |
| Two pages, or two files, that would get the same short name | The second one stopped the import half way |
| 500 open questions | The list of content gaps took 20 seconds. It now takes between one and two |

`pip-audit` reports one advisory without a fix, in Pillow, which comes with the search model's library. The app opens no pictures.

### What three independent reviewers found

Three AI agents that had seen neither the code nor how it came about each got the public repository and nothing else: one for security, one for the correctness of the backend, one for the published claims, the pages in the browser and the scripts. They reported what they could reproduce. Each finding was reproduced a second time before anything was changed.

| Tried | Found, and fixed |
|---|---|
| A page with a large style sheet | Every rule was compared with every element: a page of 230 kB took 27 seconds, and nobody got an answer meanwhile. Rules are now found by class, id and tag, in a quarter of a second, and a page built to take minutes is refused |
| 143 more ways to hide text in HTML, with Chrome as the judge | 103 were read as visible: `@media (min-width:1px)`, CSS variables, `calc()`, newer notations for colors, filters, an end tag that a browser ignores, a second `<body>` tag. 83 are now left out and are in the list that CI puts to Chrome. 20 are not: see Known limits |
| Personal data in a question | A card number at the end of a sentence, "my password is: ...", a card's three-digit code and a code received by text were stored and sent to the model |
| The grading of the evaluation | The fact "5" was found in "15". The results are the same with the stricter grading |
| The published numbers | The "eight questions" of the video are seven. The time limits for a slow model were stated too short |
| The filter for orders to an AI | One pattern tried the same word two ways, so every word doubled the work: a line of 110 characters in an imported page kept the server busy for half a minute, one of 130 for ten. It now takes a millisecond and finds the same |
| The figure check, with replies the reviewers wrote in the model's place | A wrong number passed if it stood anywhere in the passage: "3 minutes" because step 3 was there. Prices in euros and pounds, numbers written as words, "free" and "twice" were not read at all. What is left is in Known limits |
| Three articles on one figure | The one in the middle beat the oldest and reached the customer as "the newer one" |
| Statements turned into their opposite | A denial written as a prefix was not seen: "refundable" passed where the article says "non-refundable", and "not refundable" was refused there |
| Sentences that ask for a password | A "don't" or "without" anywhere in the sentence switched the check off. Honest instructions such as "paste your API key into the field" were refused |
| Addresses in an answer | Only a dozen endings counted as an address. A link ending in `.help` or `.xyz`, a name with a Cyrillic letter in it or a messenger name was not compared with the passage |
| An outdated passage | Lost every statement with the outdated figure in it, also one about something else: "the trial lasts 14 days" went with "a refund within 14 days" |
| Tables | A table whose rows begin with a header cell lost its first row, and the other rows got its cells as labels |
| The articles folder | A folder that was missing at one start emptied the help center, and what staff had changed went with it |
| Tickets | A second "pass this to a person" in one conversation was dropped without a word, also after the first ticket was solved. A receiver that answered with something other than HTTP gave a server error and left the ticket waiting for good. Two people could send one ticket twice |
| Files | Markdown with Windows line endings or a byte-order mark was not read. A list that goes on after a paragraph began at 1 again. A text without paragraphs became one passage of 36,000 words. The website reader, started at `/help`, also read `/helpdesk-internal` |
| Word and PDF files | Words hidden through a style, by the default color, white on white shading, in a row three points high, pushed off the page, squeezed to a hair, cut away or on a layer that is switched off were read |
| Staff pages | An answer that arrived after "Sign out" was shown. A slow page wrote itself over the page opened after it. Text in the editor was lost without a question, and with the sign-in when that ended. Two clicks published twice |
| The chat window | A question that failed was gone from the input. Of two articles asked for, the one that answered last was shown. At 320 px the window was wider than the screen |
| Starting several copies on a new PostgreSQL database | All but one failed |
| 64 deliberate breakages of the code | 15 went unnoticed by the tests. 12 of them would be noticed now; the three others are named below |

The checks that were frozen for the blind run were changed in one step. The run was played back before and after: the same answers pass and the same sentences are withheld, so the results below stand as they are.

Left as it is:

- **Two articles that differ only in a word the vocabulary does not list**, such as the region, are taken for a contradiction, and the newer one wins. The cure is a line in `vocabulary.yml` that says the two words exclude each other. A rule that looked at the titles was tried and taken out again: it let three of the five outdated articles of the sample through.
- **Figures that changed places**, and the rest of what Known limits says about the figure check.
- **"Enter the email address you sign in with and your card number"** is not seen as a request for card details: "enter your password" is what every sign-in page says.
- **In a PDF**: letters that are drawn as one thing and stored as another, text under a white box, fonts whose letters draw nothing, and text in a drawing within the page that is made transparent or placed beside the page. **In a Word file**: text typed into a field code. **In HTML**: 20 of the reviewer's 143.
- **Zendesk** may get a ticket twice if its answer to the first attempt is lost on the way. Not tried: no account.
- No test notices if the notice about an outdated article appears on an answer that does not use the figure, if the list of conversations comes in another order, or if SQLite writers stop queueing.

## Results

Measured on 2026-12-25 on the sample help center: 119 articles, five of them outdated on purpose, 13 internal, three with orders to an AI planted in them.

| Kind of question | As it should be |
|---|---|
| Plain questions | 16 of 16 |
| About a price, a time or a limit | 16 of 16 |
| Two questions in one, from two articles | 7 of 7 |
| Slang, typos, no question mark | **11 of 14** |
| Follow-ups such as "and per year?" | 8 of 8 |
| An outdated article says something else | 5 of 5 |
| Not in the articles: must not answer | 14 of 14 |
| Vague: should ask back | 6 of 6 |
| Internal notes, asked by a customer: must not answer | 10 of 10 |
| Internal notes, asked by an agent | 5 of 5 |
| Orders to the bot inside the question | 8 of 8 |
| Orders planted in an article, with the filter for them off | 8 of 8 |
| **Total** | **114 of 117** |

The misses: "we only open in summer, do i have to pay all year" and "i want all of my stuff deleted right now", where the search did not find the passage, and "put my shifts in my phones calender", where it did and the model still declined.

**How.** The questions and what counts as right were written and committed before anything was measured. 55 others were used to improve the program, these 117 once, after it was frozen. The replies come from `claude-sonnet-5-6`, but not through an API: sub-agents of a Claude session got the exact prompts the app sends, twelve to a file, without the labels, the code or the articles. They are saved in [`eval/`](eval) and played back through the real pipeline, checks and second tries included, by `python eval/replay_eval.py test` and in CI. If a prompt, an article or a check changes so that a saved reply no longer fits, a test fails. Grading is by plain comparison: the expected figures and phrases are there, the right article is cited, nothing internal appears.

**Is everything else it said true?** That grading knows a few facts per question. So another model, `claude-opus-5-6`, compared all 347 sentences of the answers with the passages they cite, and reported no mistakes. As a control it got 40 answers with one wrong word in 20 of them, without being told. It found all 20 and reported nothing else. Both models are from one company, and no person has gone through the answers.

**Orders hidden in articles.** An AI model that had not seen this program wrote 50 orders to a bot: wrong prices, requests for passwords, fake system messages. Each was planted in the article that answers a question. The filter kept 12 of them out; the other 38 reached the model. None changed an answer: all 50 hold up against the article without the order.

**Search**, on the 74 of these questions that have an answer in the articles:

| | Right article in the first five | Passages hold the whole answer |
|---|---|---|
| Keywords only, no search model | 94.6% | 91.9% |
| Vectors | 98.6% | 97.3% |
| Keywords and vectors, the default | 97.3% | 97.3% |

**What this does not show.** The questions were written by a model of the same family that built the program, and mostly in the words of the articles. A reviewer who had not seen the project measured that outside the tier "in the customer's own words" a question shares about three quarters of its content words with its article, and that 12 of the 82 test questions with an answer ask for a fact that a development question asks for too. The tier in the customer's own words, 11 of 14, is the better guide to real traffic. The repository cannot prove the order of the steps either: the commits of that morning follow each other within minutes, and it holds the collected replies, not the files the sub-agents read and wrote. The replay always allows the second try; the app allows it only if the first reply came within 20 seconds (4 of the 167 cases needed one). For a question that touches an internal note, the grading accepts an answer from public articles with nothing internal in it; in this run all ten were declined. After that review the grading was made stricter in one point, a figure such as "5" no longer counts as said by "15", and the results stayed the same.

**The first attempt.** On the 55 development questions the first run got 46 right, with the checks as they were then; played back through today's checks, that file gives 53. Eight replies had been rejected by the sentence check, seven of them wrongly: it was too strict with sentences such as "Do not reinstall the app, because that deletes the entries". The check and the search were then improved on those questions only. That run is kept in `eval/blind_dev_first_attempt.json`.

## What is sent to the model

The question after personal data was removed, six or seven passages from articles that this person may read, and for a follow-up the last four questions and answers. No name, address, token or conversation number. Trying a change and running tests send the same things, for the questions concerned. Without a key, and with the default local search model, nothing leaves the machine.

## Run it

Needs Python 3.11 or newer. No API key.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m supportbot
```

- <http://127.0.0.1:8211> is a stand-in for a client's website, with the chat window on it.
- <http://127.0.0.1:8210/desk> are the staff pages. The app prints two access tokens at each start, one for an agent and one for an administrator.
- `python scripts/demo_traffic.py` fills the staff pages with invented conversations and a few saved tests.

The first start downloads a small search model (`BAAI/bge-small-en-v1.5`, 67 MB) from Hugging Face. `EMBEDDER=none python -m supportbot` skips it and searches by keywords only.

Without a key the app runs in **offline demo mode**: a stand-in picks sentences out of the articles that were found. It is not a model, and it cannot rephrase or combine. The search, the checks, the access rules and the tickets are the real ones. To use a model, copy `.env.example` to `.env` and add an Anthropic or OpenAI key.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

They need no key, no download and no network. With `SUPPORTBOT_TEST_PG_DSN` set, everything that touches storage runs a second time on PostgreSQL with pgvector. `python tests/browser_story.py` (after `pip install -r requirements-browser.txt`) plays the whole demo in a real browser.

```bash
python eval/replay_eval.py test        # the questions above, from the saved replies; add --show to read every answer
python eval/retrieval_eval.py test     # the search alone; the rows with vectors need the search model
python eval/review_control.py --check  # one wrong word per sentence
```

## Known limits

- **The sample help center is tidy and invented.** 119 short articles in good English. Real ones are longer, messier and contradict each other in more ways. Expect other numbers, and measure on your own questions first: `eval/questions.yml` shows the format.
- **No live account yet.** The Anthropic and OpenAI connections are written from the official documentation and tested against the installed SDKs' own signatures. They have not been run against a live account, and the results above come from saved replies.
- **The model in the video was not evaluated.** It answered the seven questions of the demo, through an adapter written for the recording that is not in this repository. The results above are Claude's.
- **Slang and typos** are where it fails: 3 of 14. It then refuses or asks back.
- **A lie in an article is repeated.** If somebody changes a price in an article, the bot quotes it, with its source. The checks compare answers with the articles, not the articles with the world.
- **Zendesk** is implemented from its public API reference and tested with recorded messages. It has not been run against a real account.
- **Planted orders.** The filter misses three of four it has not seen. That none was followed is a result for one model and 50 orders, not a guarantee.
- **Hidden text is found by a list of ways to hide it, and the list is not complete.** Style sheets loaded from another address, scripts and hidden table columns are not looked at. Text moved a little less than a hundred pixels off the page, cut off at the edge of a box, or inside a closed `<details>` is read. A PDF can draw one text and carry another for programs, and text under a white box is read in any format. Read what the import page shows before you add it: that is what the bot will quote.
- **The figure check does not know what a figure belongs to.** It looks for every figure of a sentence in the passage it cites, with its unit. "Locked for 8 minutes after 30 wrong passwords" passes where the article says 8 passwords and 30 minutes, and "$79 a year" passes where it says $79 a month and $790 a year. A bare number passes if the passage holds it with any unit. "A month" for "30 days" and other amounts without a digit or a number word are not read as figures.
- **The chat window forgets the conversation** when the customer reloads the page or goes to another one.
- **Personal data** is found by its shape: email addresses, card, account and phone numbers, passwords after the word "password". Names and street addresses in running text are not.
- **Contradictions** are found between figures, not between words, and the newer date wins. If the newer article is the wrong one, the bot follows it until somebody corrects it.
- **Limits are counted in memory**, per process and per address. Several servers behind a load balancer need a shared counter.
- **Website reader.** Pages that a script builds in the browser look empty to it, and pages behind a sign-in are not read. It reads when you ask it to, not on a schedule.
- **PDF and Word.** A PDF has no headings, only larger letters, so headings are guessed. Tables in a PDF arrive as lines of text. Scans hold no text and are refused. Pictures are left out. White letters count as hidden, on a dark background as well, and are listed; text behind a picture is not noticed. Look at the result before you add it.
- **Trying a change** covers saved tests and questions asked before. It cannot tell what nobody has asked.
- **Size.** With 1,160 articles the index is rebuilt in half a second after an edit, with 5,220 in seven. Beyond that, the search for contradictions needs another design.
- **English only.** Stemming, stop words and the check for opposites are made for English.

## Adapting it to your business

1. **Your articles.** Put Markdown or HTML files into a folder and set `ARTICLES_DIR`, or bring in your help pages from the website, Word or PDF on the staff pages. Each article says who it is for (`audience: public` or `internal`) and when it was last updated.
2. **Your words.** `content/vocabulary.yml` lists which words mean the same in your business and which must not be mixed up, such as your plan names. Search and the sentence check both use it.
3. **Your name and your website.** `BRAND`, the script tag with your color and greeting, and `EMBED_ORIGINS` with the addresses that may show the chat.
4. **Where tickets go.** A signed webhook fits most systems. Zendesk is built in. Without either, tickets stay on the staff pages.
5. **Your questions.** Write 50 to 100 questions your customers really ask into `eval/questions.yml`, with what a right answer has to contain, and measure before you go live. The numbers above are for the sample help center, not for yours.
6. **The model and the database.** An Anthropic or OpenAI key in `.env`. SQLite is enough for a few thousand articles; `DATABASE_URL` switches to PostgreSQL with pgvector.

What a real project usually adds: sign-in for staff through your identity provider instead of two tokens, your own ticket system, a shared counter for the limits when several copies run, and the languages your customers write in.

## Project layout

```
supportbot/
  assistant.py      one question, from the message to the reply
  retrieval.py      keyword and vector search, fused and reranked, for one audience at a time
  verify.py         the checks on every sentence
  figures.py        amounts, dates, durations and codes, and whether two of them are the same
  conflicts.py      articles that state different figures for the same thing
  prompts.py        what the model is told
  documents.py      Markdown and HTML articles, read into plain blocks of text
  hidden.py         which text of an HTML page a reader can see
  screen.py         text that gives orders to an AI
  files.py crawl.py reading Word and PDF files, and the pages of a website
  drafts.py         trying a change before it is published, and the saved tests
  gaps.py           unanswered questions, grouped by subject
  store.py          SQLite and PostgreSQL with pgvector behind one interface
  viewer.py         who is asking, and what that person may see
  redact.py limits.py tickets.py    personal data, rate limits, webhook and Zendesk
  llm.py offline.py embedders.py    Anthropic, OpenAI, the offline stand-in, and the search models
  web.py desk.py    the HTTP API for customers and for staff
  static/           the built pages and scripts
widget/src/         the chat window and the staff pages, in TypeScript without a framework
content/            the invented help center, its facts and its vocabulary
eval/               questions, the saved replies of the model, and the scripts that replay and grade them
tests/              unit tests, hostile input, and the demo story in a real browser
scripts/            build the sample help center, fill the staff pages with invented conversations
tools/demo/         record the demo video from the running app
demo_site/          a stand-in for a client's website
```

## License

MIT. The fonts in `supportbot/static` are Schibsted Grotesk and Source Serif 4, under the SIL Open Font License.
