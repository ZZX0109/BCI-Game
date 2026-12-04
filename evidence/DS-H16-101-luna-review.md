# DS-H16-101 Independent Source Review

## Review identity and boundary

- Review assignment: read-only adjudication of the pinned AEQ/VEQ source cards at `6d31995634e82b859cadf80543ec36d8afa796f2`.
- Requested delegated route: `gpt-5.6-luna`, reasoning `max`.
- Session ID: not exposed by the collaboration tool; an authenticated scheduler route receipt is still unavailable.
- The reviewer changed no files, branch, Blackboard state, or task owner. The minimal evidence corrections below were applied afterward by Codex and are identified separately in the task receipt.
- No questionnaire item wording is reproduced. Article license is kept separate from instrument-use/adaptation permission.

## Adjudication

| Source record | Review result |
| --- | --- |
| `AEQ-2018-FRONTIERS` | The full-text article supports the 25-item proposal, six original categories, seven-point `-3..+3` coding and the reported scoring proposal. It is a proposal, not a new validation cohort. The article is CC BY 4.0; no separate instrument-specific reuse terms were identified, so those remain `OPEN`. |
| `AEQ-2021-FRONTIERS` | The article supports the 16-item revision, four interrelated core subscales, nine experiments, 443 completed questionnaires and reported alpha values. The article is CC BY 4.0; instrument-specific terms remain `OPEN`. The agency mapping required correction (below). |
| `AEQ-2025-IEEE-PROGRAM` / `AEQ-2025-PREPRINT-ABSTRACT` | The public abstracts support repeated exposure (2–5 sessions about two weeks apart), qualitative reliability descriptions and undergraduate `n=58` only when attributed to the preprint record. Exact coefficients, full text and reuse permissions remain `OPEN`. The preprint status must remain visible. |
| `VEQ-2020-PUBMED` / `VEQ-AUTHOR-SITE` / `VEQ-CHINESE-SIMPLIFIED-PDF` | The accessible abstract and author materials support 12 items, three factors, 1–7 coding (with 0–6 also allowed), and the reported development samples (three experiments, `N=196`; fourth study, `N=22`). The author page links a Simplified Chinese translation, which establishes availability only. It does not establish Chinese psychometric validation or norms. Reuse/adaptation terms remain `OPEN`. A third construct was missing from the card (below). |
| `AEQ-CLINICAL-2022-PMC` | The study reports 16 post-stroke participants and an Italian six-question subset of the 2018 AEQ, scored on a seven-point `-3..+3` scale. This is clinical feasibility/use context, not full-instrument validation or Neuralife efficacy. Publisher terms identify the article as CC BY 4.0; separate questionnaire-use/adaptation authorization remains `OPEN` (below). |

## Reproducible defects and corrections

1. **Clinical article license conflated with instrument permission.** The source record had `article_license.status=OPEN` because instrument-specific reuse permission was unknown. The publisher copyright notice explicitly identifies the article as CC BY 4.0. The record now reports the article license and publisher evidence URL separately, and the clinical-use record retains `instrument_use_permission.status=OPEN`. The AEQ card's instrument-level permissions remain `OPEN`.

2. **VEQ third factor omitted from `constructs`.** Its scoring already listed Change/body-schema change and its self-location mapping correctly said `NOT_EQUIVALENT`, but the construct array only contained ownership and agency. The array now includes `perceived_body_schema_change`; it is not relabelled as self-location.

3. **AEQ-2021 agency mapping assigned incorrectly.** The prior record said agency/motor-control items contribute to Response and Multi-Sensory. The article instead gives an optional `Agency = R3 + R13` sub-score. In the primary four-score solution, R3 appears in Appearance and Multi-Sensory, and R13 in Ownership and Multi-Sensory. The manifest and task note now reflect this without reproducing item text.

## Supporting primary sources

- [AEQ 2018 publisher article](https://www.frontiersin.org/journals/robotics-and-ai/articles/10.3389/frobt.2018.00074/full)
- [AEQ 2021 publisher article](https://www.frontiersin.org/journals/virtual-reality/articles/10.3389/frvir.2020.575943/full): core formulas and optional agency score in section 5.1.1; article CC BY notice in Copyright section.
- [IEEE VR 2025 program](https://ieeevr.org/2025/program/papers/) and [accessible preprint record](https://www.researchgate.net/publication/388724353_The_Reliability_and_Validity_of_the_Avatar_Embodiment_Questionnaire)
- [VEQ PubMed record](https://pubmed.ncbi.nlm.nih.gov/32941148/), [author questionnaire/download page](https://sites.google.com/view/virtualembodimentquestionnaire/download-the-questionnaire), and [author-linked Simplified Chinese PDF](https://rothnroll.de/download/VEQ-Questionnaire-chML4.pdf). The author page directly lists the three factors and scoring; translated availability does not establish Chinese validity.
- [2022 clinical feasibility paper, PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9465047/), [publisher article and CC BY notice](https://www.frontiersin.org/journals/robotics-and-ai/articles/10.3389/frobt.2022.906424/full), and [official supplementary material](https://pmc.ncbi.nlm.nih.gov/articles/instance/9465047/bin/DataSheet1.PDF)
- [2026 Chinese rehabilitation proof-of-concept article](https://castjournals.cast.org.cn/joweb/txxb/CN/1332764281386906141): healthy-volunteer use only; Chinese translation procedure, item-level scoring and psychometric validation remain open.

## Remaining open claims

- Instrument-specific permission for administration/adaptation is not inferred from an article's CC BY license.
- Chinese psychometric validation and norms are not established by a downloadable translation.
- AEQ-2025 full text and exact reliability coefficients are unavailable in the reviewed sources.
- The 2026 Chinese study does not establish a validated Chinese instrument or stroke-patient evidence.
- VEQ exact coefficients are not claimed from abstract/download-page access; the accessible summary reports sample design and factor structure.
