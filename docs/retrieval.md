# Start with an arXiv abstract search

To collect sources for `research`, use `--topic` and `--arxiv-query` in place of
`--brief`. For example, set these three options alongside your output directory
and driver options.

```console
--topic "Which experiments improve early research decisions?" --arxiv-query 'ti:"research taste" OR abs:"experiment selection"' --limit 5
```

The search sends the query and result settings to the [arXiv API](https://info.arxiv.org/help/api/user-manual.html).
Keep unpublished details out of the query. A later model call can also send
the topic and retrieved sources to the configured model provider.

To inspect and curate results **before** running any model, use the helper
from an environment with the package installed.

```python
from pathlib import Path
from agentic_research.retrieval import make_brief

brief = make_brief(
    Path("../abstracts"),
    "Which experiments improve early research decisions?",
    query='ti:"research taste" OR abs:"experiment selection"',
    limit=5,
)
print(brief)
```

The destination must be new. It receives a dated `brief.json`, one UTF-8 text file
per abstract, and `retrieval.json` recording the search. Reuse the snapshot with
`--brief ../abstracts/brief.json` for reproducible inputs. The search makes one
request for up to 20 relevance-ranked papers (default 5), with a 20-second
socket timeout and 1 MiB response cap. Follow the
[arXiv rate limits](https://info.arxiv.org/help/api/tou.html) across runs.
Leave at least three seconds between requests and use one connection at a time.

The source URL and local ID retain the version suffix when arXiv supplies one.
The brief records the original submission date and UTC access date. Each text
includes the revision date and authors. Whitespace is normalized, so quote
checks use the saved text. Results cover abstracts only. Check claims against
full papers and add contrary evidence to a new brief before drawing conclusions
about novelty. For an empty or failed search, adjust the query or supply an
existing local brief.
