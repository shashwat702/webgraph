# Question evidence for changing sources

Open **Data & graph → Local sources → Try comparison example**. Two fictional
library notices differ in their Saturday opening hours and exhibition. The app
shows two passages added and two removed. Open the evidence for each question:

| Question | What the demo shows |
| --- | --- |
| What are the Saturday opening hours? | The old and new passages differ. Hours changed from 10:00–16:00 to 09:00–17:00. |
| How many books can I borrow? | The passage still says six books. |
| Is bicycle parking available? | The two notices contain no matching passage. |

**Download comparison report** saves the selected versions, source details,
matching passages with their locations, and the page differences shown in the
app. The example uses built-in text and leaves the source library untouched.

To try the same workflow with your own data, select a source, enter a question,
and choose **Save question**. Use **Refresh website** to capture a new snapshot
of a public page. For an imported project file or a linked local file, save your
edit on disk and open **Compare versions** to check it automatically. To track
an existing uploaded snapshot in Chrome or Edge, select it and choose **Link
original file** once. The comparison highlights removed and added wording.
**Web extraction audit** shows the last operation and the evidence behind it.

## Related work

- [WebCQ](https://sites.cc.gatech.edu/projects/disl/CQ/papers/wwwj.pdf) is a close
  precedent for tracking relevant page changes. WebCQ uses configurable page
  sentinels and notifications. This workspace compares the passages returned
  by a saved question over two user-selected copies of a page or file.
- [Microsoft GraphRAG](https://arxiv.org/abs/2404.16130) uses graph communities and
  summaries for question answering across a corpus. This feature checks how
  the evidence retrieved for one source changes across versions.
- [Zep/Graphiti](https://arxiv.org/abs/2501.13956) tracks evolving facts and their
  validity as part of agent memory. This workspace makes a specific page-level
  comparison inspectable in the browser and exportable as a report.

## What the comparison measures

The local workflow recomputes the top three keyword-ranked passages for each
question on both saved versions. It separates added or removed matching text
from a change in ranking among passages that still exist. The library example
demonstrates how question-level retrieval gives a more focused result than
reading the complete page difference. The related systems are design comparisons.
The demo does not measure accuracy or speed against them. The comparison concerns
retrieved text, and semantic equivalence and factual truth require interpretation.
