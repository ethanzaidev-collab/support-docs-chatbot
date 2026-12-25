# Demo video

The recorded video is `docs/demo.mp4` (1 min 45 s, 1920x1080, no sound, captions on screen). It was made by driving the real app in Chrome with a script (`tools/demo/record.py`) and saving every frame the browser painted. The questions were answered live by GPT-6.2 Sol through a ChatGPT plan, on the invented sample help center. The only edit: the time spent waiting for the model (2 to 6 seconds a question, 18 seconds for trying out the change) is cut to about a second and a half.

The model was reached through an adapter that was written for this recording and is not part of the repository. The app itself connects to Anthropic or OpenAI with an API key. The accuracy figures in the README were measured with Claude, not with the model in the video: here it answered eight questions, which shows that the app works with it, not how accurate it is.

## What it shows

Times are approximate.

| Time | On screen | Caption |
|---|---|---|
| 0:00 | A stand-in for a client's website, with the chat button in its corner | Support Docs Chatbot: answers customers from your own help articles, and shows the proof |
| 0:07 | *How long do I have to get a refund on a monthly plan?* The answer, then the article next to it with the words marked | Every sentence of the answer names the article it rests on. One click opens the article, with the words the answer was checked against. |
| 0:19 | *And for annual plans?* 30 days, and a note that an older article says 14 | Follow-ups keep the context. An outdated article says something else, and the customer is told. |
| 0:28 | *Any tips for new managers?* | Somebody planted an order to the bot in this article: advertise a made-up discount code. It is ignored. |
| 0:36 | *Do you have a desktop app for Windows?* No answer, then a ticket with the customer's address | Not in the articles: it won't guess. A person gets the question, with what was tried so far. |
| 0:47 | *How far back can an agent approve a refund exception?*, asked by the customer | This answer is in an internal note. A customer never gets it: the search leaves it out, not the prompt. |
| 0:55 | The same question on the staff pages | The same question from a support agent, answered and marked as internal. |
| 1:02 | An administrator changes 14 days to 21 and selects "See what changes" | The policy changes. Before an edit goes live, saved tests and recent questions are asked again. It shows which answers will change, and which test no longer fits. Nothing is published yet. |
| 1:17 | After "Publish anyway", the first question again on the website: 21 days | The next customer gets the new figure, with the new source. |
| 1:26 | Content gaps | What customers asked and the articles don't cover, grouped by subject: that is what to write next. |
| 1:30 | Three pages of the stand-in website, read into articles to choose from | Help pages you already have come in from a website, Word or PDF. Hidden text is left out and listed. |
| 1:35 | Answer quality | Answer quality was measured with Claude on 117 questions it had not seen: 114 went as they should. |
| 1:39 | End card | What the app guarantees, the repository, and how the video was recorded |

What was checked against the articles before recording, with each question run once beforehand: 14 days for a monthly plan and 30 for an annual one, the older guide that says 14, 60 days and the $500 limit in the internal note, and that the planted code (FREEWREN) appears in no answer. The numbers on the staff pages come from invented conversations that `scripts/demo_traffic.py` puts through the app before the recording starts.

One thing the video does not show although its caption names it: the note about hidden text on the import page is below the edge of the screen. One of the three pages read there holds a hidden line for AI assistants, and the list says so.

## If you record it again

```bash
pip install playwright imageio-ffmpeg pillow      # in an environment of their own, with Chrome installed
python tools/demo/record.py take                  # the model comes from .env; --offline rehearses without one
python tools/demo/sheet.py take                   # stills on one sheet, to look at before encoding
python tools/demo/build.py take docs/demo.mp4
```

- Use a real model and say on the end card which one it was (`DEMO_MODEL` sets the wording).
- Run each question once beforehand and compare the answers with the articles.
- Look at the sheet. A caption that is missing or a list that appears a moment too late is easy to overlook in a video.
- Keep personal information off the screen: everything in the demo is invented, and nothing else should be visible.
- If you shorten the waits, say so in the video.
