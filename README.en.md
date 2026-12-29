# Jianhao · Travel Roadbooks

[中文说明](README.md) · [Releases](https://github.com/awangwang123/jianhao-travel-planner/releases) · [Report an issue](https://github.com/awangwang123/jianhao-travel-planner/issues)

Plan a trip with an AI assistant and save the result as a single HTML file. Open it on your phone to find the day's route, reservations, meal suggestions and budget, even when you're offline.

**For an English roadbook**, ask your assistant to set `meta.lang` to `"en"` and write the itinerary, table headings, captions and spending notes in English. The engine switches the navigation, reading controls and budget labels. Keep Chinese place names for taxis and directions. Try the [English example](#generate-the-english-demo) or download the Chinese preview below.

[Download the interactive demo](preview/yunxi-3days.html) · [Phone preview](preview/demo-mobile.png) · [Desktop preview](preview/demo-desktop.png)

On GitHub, open the demo file page and download `yunxi-3days.html`. Open the saved file in a browser. Tap 目录 (Menu) on a phone or use the sidebar on a computer. The three-day trip is fictional. You can explore it offline without installing anything.

## Generate the English demo

Download the release ZIP, `setup_pack.py` and `SHA256SUMS.txt` from the same release into a new folder. Use the packaged ZIP instead of GitHub's automatically generated source archive. In the first command, substitute the actual ZIP filename and its checksum from `SHA256SUMS.txt`.

```bash
python3 setup_pack.py "jianhao-travel-planner_v1.24.zip" --sha256 "REPLACE_WITH_ZIP_SHA256" --work "jianhao-travel-planner"
cd "jianhao-travel-planner"
python3 tools/pipeline.py full fixtures/demo/demo_en.json willow.html
```

Run one line at a time. On Windows, use `py -3` in place of `python3`. Stop if setup fails or the target folder already exists. If you already have a complete checkout, run only the last line from the project root.

Open `willow.html` in a browser. In **Menu → Budget**, check the two-person total of CNY 580 (CNY 290 each). The room costs 260, meals 260, shuttles 20 and museum tickets 40. Intercity tickets and shopping are excluded. All places, times and prices are fictional. The [two-day example](fixtures/demo/demo_en.json) runs offline with maps and photos off.

## Try the Chinese demo

Run `python3 tools/pipeline.py full fixtures/demo/demo_full.json my-demo.html` and open `my-demo.html` in a browser. The fictional three-day trip includes six illustrations and no maps. On a phone, open 目录 and choose 第 2 天 or 预算. On a desktop, use the sidebar. The main budget is CNY 2,050 for two people, excluding local transfers, pier storage and optional extras. All example prices and places are fictional. Regenerate older files to get the new mobile navigation.

## Plan a real trip

> Make a three-day English roadbook for Hangzhou. Use English and Chinese place names, show how to reach the correct station and list exactly what the budget covers. Include route maps and photos. Flag anything that still needs confirmation.

New data files support `python3 tools/pipeline.py new Hangzhou --days 3 --start 2027-03-16 --lang en`. Replace the illustrative date. Fill in the resulting file before rendering. Existing HTML files need to be regenerated from their data. On mobile, open **Menu** to change text size, print or return to the top.

1. Keep `SKILL.md`, `assets/` and `tools/` together. Give the folder to an assistant that can read and write files, run Python and look up current information. A chat-only assistant can help draft a plan.
2. Specify the departure city, dates, party, travel pace and budget. Say whether the budget includes travel to and from the destination.
3. Choose route maps and daily photos independently before generation. With both off, the schedule, navigation and budget remain available.
4. Ask for a local HTML file, source notes and any unresolved questions. Check connections, tickets and prices before you travel. Web links and live services need a connection.

Working with the tools directly? See the [quick start](QUICKSTART.md) and [data guide](schema.md) in Chinese. Map imagery and photo processing may require Pillow and network access. Browser checks need Playwright and a browser. Automated checks cannot verify a booking or establish that a fare is current.

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
