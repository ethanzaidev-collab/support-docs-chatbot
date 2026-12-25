# Upwork portfolio entry

The result below comes from the blind run recorded in the README. Update it if you re-run the evaluation with another model.

## Title

Support Chatbot That Answers Only From Your Help Docs, With Sources

## Your role

AI Developer (personal demo project, built end to end)

## Description

The form takes up to 600 characters. This is 559.

A support chatbot that answers only from a company's help articles, and proves it. Every sentence names its source, and code checks each amount, date and duration against that passage before a customer sees it. A question the articles don't cover becomes a ticket for a person, not a guess. Internal notes stay out of customer answers. Staff try an edit on saved tests before it is published, and see what customers asked that no article covers. Blind test with Claude: 114 of 117 unseen questions went as they should. Personal demo project on synthetic data.

## Longer text

For a text block among the contents of the project, if the form offers one. It also serves as the text of a proposal.

**Problem.** A support bot that invents a refund period or quotes an outdated article costs more than it saves. Most chatbots built on a company's documents cite sources, but nobody checks whether the cited passage really says what the answer says, and the people who look after the articles cannot see what a change will do to the answers.

**Solution.** I built a chatbot for a company's help center that answers only from the articles and proves it. Every sentence names its source, and code compares it with that passage before a customer sees it: each amount, date and duration has to be there, and a sentence that fails is withdrawn as a whole. A question the articles do not cover gets "I won't guess" and a ticket for a person, with the conversation attached. Internal notes are kept from customers where the search reads its passages, not by asking the model. When two articles contradict each other, the newer one is followed, the customer is told, and the pair is listed for the team. Text hidden in a page, and text that gives orders to an AI, is left out when articles are imported and reported. For the people who run the help center there are staff pages: what customers asked and the articles do not cover, grouped by subject; an editor that tries a change on saved tests and recent questions before it is published, with every earlier version to go back to; a trace of how each answer came about; and import from a website, Word or PDF. The chat window goes on any website with one script tag and takes the site's color. It runs on SQLite or on PostgreSQL with pgvector, and tickets can go to a signed webhook or to Zendesk.

**Result.** In a blind run with Claude on 117 questions it had not seen, 114 went as they should; the three misses were two refusals and one question back, not wrong answers. No internal text reached a customer. Fifty orders written by another model were planted in the articles, and none changed an answer. The questions, the raw replies of the model and a script that replays them are in the repository, and CI replays them on every push together with 1,413 automated tests, a demo story in a real browser, and 215 ways of hiding text, most of them compared with what Chrome draws. The README lists what the review found and fixed, and what is still not covered.

**Stack.** Python, FastAPI, SQLite, PostgreSQL with pgvector, BM25 and local embeddings, TypeScript without a framework, Anthropic and OpenAI APIs, Playwright.

This is a personal demo project on synthetic data. The company in it is invented, and no client data is used.

## Skills to tag

AI Chatbot, Retrieval-Augmented Generation, Python, FastAPI, PostgreSQL

(The form takes five.)

## Attachments

1. Cover image: `docs/images/demo-answer-with-source.jpg` (the chat window with the cited article open next to the answer).
2. Demo video: `docs/demo.mp4` (1 min 47 s, captions on screen, no sound). Upload the file (5.3 MB). If the form refuses it, put it on YouTube and paste the link.
3. More images if the form allows: `demo-try-a-change.jpg`, `demo-content-gaps.jpg`, `demo-answer-quality.jpg` in `docs/images/`.
4. Link to the GitHub repository: https://github.com/ethanzaidev-collab/support-docs-chatbot
