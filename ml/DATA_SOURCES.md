# Readiness model (M1): data and provenance

**The model is trained locally. It is not a pretrained model.**

## Search for a pretrained model (December 2026)

| Candidate | Why it was not used |
|---|---|
| Hugging Face `SkyLeopard/placement-season` (random forest, Apache-2.0) | Needs IQ and other inputs this system does not collect |
| Hugging Face `hridayeshdebsarma6/placement-prediction` | Features map well, but no licence, and it ships only pickle files, which run code when loaded |
| Other "placement" models on the Hub | Different inputs, no licence, or unrelated tasks |

## Data used

Campus Recruitment ("Factors affecting campus placement"), published by Ben Roshan D, 215 rows.

- Downloaded from GitHub `colema13/Placement_Data_Full_Class`, commit `c1499016`.
- Licence: listed as CC0 / public domain on OpenML (data set 43307). The GitHub mirror has no licence file.
- It describes MBA students at one campus in India. The publisher presents it as class data; how it was
  collected cannot be verified.

## Feature mapping

| Dataset column | Our value | Note |
|---|---|---|
| `ssc_p` | 10th percentage | direct |
| `hsc_p` | 12th or diploma percentage | direct |
| `degree_p` | CGPA x 9.5 | **imputed** by the common conversion |
| `etest_p` | aptitude assessment score | a different test, used as a proxy |
| `workex` | has at least one internship | proxy: the dataset means work experience |
| `status` | label: placed / not placed | |

Unused: gender (deliberately), MBA percentage, specialisations, boards, salary. Programming,
communication, projects and certifications have no matching column, so the ML probability ignores them;
they count in the rule-based part of the score.

No synthetic rows are added.

## Performance

See `artifacts/metrics.json` and the charts beside it. On the 43 held-out rows: accuracy 0.81, ROC AUC
0.93, against 0.70 accuracy for always predicting "placed". The test set is small, so expect wide
uncertainty, and none of this measures accuracy on Sri Balaji Polytechnic students. Retrain once local
outcomes exist.
