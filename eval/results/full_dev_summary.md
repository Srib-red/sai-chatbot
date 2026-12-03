## Full pipeline (full, split=dev)

| Metric | Result |
| --- | --- |
| Overall accuracy | 90.0% (27/30, 95% CI 74-97%) |
| Answer accuracy (answerable) | 83.3% (15/18, 95% CI 61-94%) |
| Refusal accuracy (not in data) | 100.0% (7/7, 95% CI 65-100%) |
| Hallucination rate (answered when it should refuse) | 0.0% (0/7, 95% CI 0-35%) |
| Follow-up accuracy | 100.0% (5/5, 95% CI 57-100%) |
| Retrieval hit rate (right fact in top 5) | 100.0% (23/23, 95% CI 86-100%) |
| Latency mean / median / 90th percentile / max (s) | 21.0 / 16.7 / 40.4 / 103.6 |

**Answerable questions by type**

| Type | Correct |
| --- | --- |
| casual wording | 3/3 |
| general | 1/1 |
| school on one day | 2/2 |
| semester list | 5/8 |
| subject by name | 3/3 |
| subject with school+sem | 1/1 |

**Failures (3), read these and explain them in the report**

- #34 [answerable] What are the exam dates for SOAI semester 3?  ->  Monday 7 December 2026 - Frontiers of ML (ABAI2005L);  Tuesday 8 December 2026 - Differential Equations (ABAI1002L);  Wednesday 9 December 2
- #45 [answerable] give me 5th sem SAS exam details  ->  I don't have that information in my verified data. Please contact the university administration office or check the official website.
- #47 [answerable] give me 7th sem SOL exam details  ->  I don't have that information in my verified data. Please contact the university administration office or check the official website.

Whole run took 12.3 minutes. Rows with needs_review = yes in the CSV should be checked by hand before you quote these numbers.
