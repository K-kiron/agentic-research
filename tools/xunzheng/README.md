# Xunzheng research viewer

Xunzheng is a local Chinese-language viewer for the first paired taste trial.
It has a pixel-art station, a progress panel for each role, comparisons for
108 proposals, and a zoomable diagram for each proposal. The interface works
without model credentials. No part of the viewer starts an experiment.

## Build a private copy

From the checkout root, run one of the following commands with Python 3.11 or
newer. Use a new output directory outside any Git checkout. The builder uses the
standard library and does not download anything.

```console
python tools/xunzheng/build_viewer.py --evidence "/path/to/Taste_Ablation_Evidence.zip" --output "../private-viewer"
```

The archive must match the first trial's pinned manifest and frozen choices.
The importer checks file hashes, ballot identities, retained responses, and
evaluation records. It never extracts or runs code from the ZIP. The repository
contains the interface, curated diagram definitions, and Chinese display text.
It omits the private evidence archive, generated data, and original review notes.
The evidence build describes changes from the diagrams and reports frozen choices.

To retain the original local review commentary, use your existing first-trial
viewer directory with its original `data.js` and `live-events.js` instead.
Only those two files are read, and their expected digests are checked.

```console
python tools/xunzheng/build_viewer.py --viewer "/path/to/original-viewer" --output "../private-viewer"
```

**Keep the entire output private.** The self-contained HTML includes the trial
texts, identity mappings and scores. The order in which LIVE reveals results
is a presentation feature. Anyone with the file can read the complete archive.

## Use the viewer

Open `Xunzheng.html` in a desktop browser.

- **REPLAY** groups records into research steps. Select REPLAY again to choose
  a card, question or the entire run. Open a diagram with 图解 and select a node
  to inspect its source fields. The diagram compares the original proposal
  with the anonymous version shown to the jury. It describes the proposed
  research design and does not establish that the research was performed.
- **LIVE** simulates sequential arrival in memory. The role panels and sprites
  reflect concurrent requests across all questions. Select a card to pin it.
  Select 本卡演化 to follow its text, or 提案演化 to inspect available versions.
  A failed request does not add a vote. Rankings appear after the selection
  freeze. Switch back to REPLAY to return to your previous archive position.

The simulation preserves 1,854 ledger entries, with 927 starts, 925 successful
responses and two failures. It also places 62 milestones according to protocol
dependencies. The 1,916 events use a simulated clock because the ledger does
not supply exact elapsed times. The four role totals count retained steps and
milestones. Locked votes and blind reviews can arrive out of order.

## Simulate file writes

For a real file-backed simulation, run the following from the **output**
directory or double-click `Start-Live.cmd` there on Windows.

```console
python -B live_server.py --interval 0.35
```

Open the printed loopback URL. The writer creates a private temporary JSONL
journal and the browser reads its committed prefix. Pausing the display leaves
the writer running. On reconnect the viewer catches up from its previous cursor.
The server binds to 127.0.0.1 and only serves the viewer and its read-only
event endpoint. Keep the printed URL local. Stop the writer with Ctrl+C.
To continue from the same journal, run the command below and open the new URL.

```console
python -B live_server.py --resume "/path/to/journal.jsonl"
```

The file writer only accepts this viewer's archived stream. Live production
ingestion of arbitrary new research runs is outside its scope.

## Verification

From this source directory, run the standard-library fixture tests. They need
no private archive, credentials or external services. Server tests use loopback.

```console
python -B -m unittest discover -v
```

Optional browser checks run from the private output directory. They require
Node.js, Playwright and Chromium. Set `PLAYWRIGHT_PATH` or `CHROME_PATH`
to use an existing module or browser installation. Set `CAPTURE_GRAPHS`
only to a private folder if screenshots are needed.

```console
node verify-live.cjs
node verify-live.cjs --journal
node verify-flows.cjs
node verify-mobile.cjs
```

The first check steps through all events with a controlled clock. The second
uses a temporary local writer and exercises disconnection and recovery.
The remaining checks cover source fields, diagram layout, and emulated touch
viewports.
