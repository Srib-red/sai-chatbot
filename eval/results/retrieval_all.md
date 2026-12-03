### Retrieval: which search method finds the right fact?

Hit rate = the correct record is among the top 5 retrieved facts (answerable questions). 'Nothing retrieved' = share of not-in-data questions where retrieval returned nothing, so the bot refuses without calling the LLM (higher is better).

| Method | Hit rate (top 5) | Nothing retrieved on not-in-data |
| --- | --- | --- |
| Keyword only | 90.0% (54/60, 95% CI 80-95%) | 88.0% (22/25, 95% CI 70-96%) |
| Vector only | 93.3% (56/60, 95% CI 84-97%) | 44.0% (11/25, 95% CI 27-63%) |
| Hybrid (ours) | 100.0% (60/60, 95% CI 94-100%) | 44.0% (11/25, 95% CI 27-63%) |

### Distance threshold sweep

A higher threshold lets more facts through: hit rate goes up but the bot refuses less. Pick the value where both are good.

| Threshold | Vector: hit rate | Vector: nothing retrieved on not-in-data | Hybrid: hit rate | Hybrid: nothing retrieved on not-in-data |
| --- | --- | --- | --- | --- |
| 0.35 | 93% | 64% | 100% | 64% |
| 0.40 (current) | 93% | 44% | 100% | 44% |
| 0.45 | 93% | 28% | 100% | 28% |
| 0.50 | 93% | 4% | 100% | 4% |
| 0.55 | 93% | 0% | 100% | 0% |
| 0.60 | 93% | 0% | 100% | 0% |
| 0.65 | 93% | 0% | 100% | 0% |
| 0.70 | 93% | 0% | 100% | 0% |
