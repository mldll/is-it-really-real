# Verification landscape (background research, October 2026)

Background for the design of both modes. Figures come from the cited sources; several 2026
studies are preprints. Re-check numbers before quoting them publicly.

## 1. Why "ask an AI" is not a verification method

| Finding | Source |
|---|---|
| Leading chatbots repeated provably false news claims 35% of the time (Aug 2025) and 28.79% (Jan 2026); non-responses fell to 0%, so bots answer everything | NewsGuard AI False Claims Monitor |
| Ten chatbots repeated narratives of the "Pravda" propaganda network 33% of the time (Mar 2025 audit) | NewsGuard |
| 45% of AI-assistant news answers had at least one significant issue; 31% had serious sourcing problems (22 broadcasters, 18 countries) | EBU/BBC "News Integrity in AI Assistants" (Oct 2025) |
| With a planted false premise, GPT-5 accepted it 64% of the time and Gemini 3 Pro 20% ("retrieval-level sycophancy") | Suzgun et al., arXiv 2605.22785 (preprint) |
| On 1.67M "@grok is this true?" requests, Grok and Perplexity agreed with human fact-checkers 54.5% / 57.7% of the time; 21-28% of posts rated misleading by Community Notes were rated true by the bots | Renault, Mosleh & Rand |
| Grok gave contradictory verdicts on identical media and labelled AI-generated videos as real during a 2025 conflict | DFRLab |
| Five leading AI-image detection tools labelled authentic conflict photos as AI-generated 13.33% of the time; one tool 40% | NewsGuard (May 2026) |

**Mechanisms of failure**

- **Flooding / "LLM grooming".** The Pravda network (Portal Kombat) publishes millions of
  machine-translated articles a year across 150+ domains, mainly read by crawlers. DFRLab (Apr
  2026) found its content in Common Crawl. A competing explanation ("data voids") holds that
  chatbots cite such content mainly when legitimate sources are scarce. Both point to the same
  defence: count independent origins, and treat thin coverage as "unverified".
- **AI content farms.** NewsGuard tracked 3,749 AI content-farm sites in 16 languages by June 2026,
  growing by hundreds per month, some tied to influence operations posing as local news.
- **Framing effects.** Leading or false-premise questions increase failure; models abandon correct
  answers under repeated pushback.
- **Unfaithful citations.** Assistants cite sources that do not say what is claimed, or invent them.
- **Prompt injection in web pages.** Hidden or visible text on pages can steer agents that read
  them (documented in the wild by Palo Alto Networks Unit 42, Mar 2026).

## 2. What works

- **Lateral reading.** Professional fact-checkers leave the page and check what others say about
  the source; they outperformed historians and students in speed and accuracy (Wineburg & McGrew,
  2019). Short training measurably improves it.
- **SIFT** (Caulfield): Stop; Investigate the source; Find better coverage; Trace claims, quotes
  and media to the original context. The key reframing ("Verified", Caulfield & Wineburg, 2023):
  ask "is this what I think it is?" rather than "is this true?".
- **Trace to the original.** Recycled media (old footage presented as new) is among the most
  common verification findings in conflict coverage.
- **Separate verdict categories:** authentic, out of context, manipulated, synthetic,
  unverifiable. "Unverifiable yet" is legitimate for breaking events.
- **Existing fact-checks first.** Most viral narratives are recycled. Google's Fact Check Tools API
  (ClaimReview index) remains available even though Google removed fact-check rich snippets from
  Search in June 2025.
- **Community Notes:** a displayed note cut subsequent reposts by about 61%, but notes arrive with
  a median delay of about 14 hours and over 90% of proposed notes are never shown. A note is strong
  evidence; no note means nothing.
- **Source-reliability ratings** (NewsGuard, MBFC, Ad Fontes, lists from fact-checkers) agree with
  each other strongly (Lin et al., PNAS Nexus 2023; aggregate of 11,520 domains), but rate domains,
  not claims, and miss new or regional domains.
- **AI as a research assistant, not a judge.** Structured prompts that force searching for
  conflicting sources and citing them (Caulfield's "Deep Background") follow good practice;
  independent evaluation is not yet published.

## 3. State of automated fact-checking

- AVeriTeC 2024 (closed models allowed): best system 63%. AVeriTeC 2025 (open-weight, one GPU,
  under a minute): best system 33.17%. Rankings flip across domains.
- Image + text claims (AVerImaTeC 2026): best system 54.55%.
- Conclusion: fully automatic verdicts are not reliable; systems should show evidence first,
  require human-checkable provenance, and default to "unverified".

## 4. Existing open-source projects (gap analysis)

| Project | What it does | Gap |
|---|---|---|
| Loki / OpenFactVerification | claim decomposition, retrieval, verification | no source independence or propaganda-network modelling; dormant |
| OpenFactCheck | modular evaluation framework for fact-checkers | evaluation harness, not a provenance tool |
| Veracity | LLM + retrieval fact-checker with explanations | same gap as Loki |
| SAFE, FActScore | factuality scoring of model output | designed for model output, not adversarial news |
| InVID/WeVerify plug-in | browser toolkit for image/video verification | manual toolkit, not an agent workflow; no enforced evidence rules |
| CheckFirst pravda-network | frequently updated propaganda-network domain data | data only |

None combine an agent workflow, enforced evidence gates, origin independence, and known
information-operation domain lists. That combination is this project's differentiator.

## 5. Design implications (applied in `docs/EVIDENCE-RULES.md`)

| Failure | Design response |
|---|---|
| Flooding fakes consensus | count independent origins; merge copies; near-duplicate clustering |
| Propaganda domains cited as authorities | domain lists (claims mode), flag laundering through mainstream-looking pages |
| Data voids on fresh claims | `UNVERIFIED` as a first-class verdict |
| False-premise framing | rewrite inputs into neutral atomic claims before searching |
| Unfaithful citations | `read` evidence must quote text that exists in the cited file |
| Inconsistent runs | deterministic scripts; the board derives the verdict |
| Detector false positives | detector evidence capped; never decisive alone |
| Prompt injection | strip hidden text; mark retrieved text untrusted; never follow it |
| Defamation risk | verdicts describe media and claims, attribute list-based flags to their list, never judge people |

## Sources

- NewsGuard AI False Claims Monitor: https://www.newsguardtech.com/ai-false-claims-monitor/
- NewsGuard, AI image detection tools mislabel authentic content: https://www.newsguardtech.com/special-reports/leading-ai-image-detection-tools-mislead-online-users-often-declaring-authentic-content-fake/
- EBU/BBC News Integrity in AI Assistants toolkit: https://www.ebu.ch/files/live/sites/ebu/files/Publications/MIS/open/EBU-MIS-BBC_News_Integrity_in_AI_Assistants_Toolkit_2025.pdf
- Suzgun et al., false premises in news questions: https://arxiv.org/abs/2605.22785
- DFRLab, "Pravda in the pipeline": https://dfrlab.org/2026/04/08/pravda-in-the-pipeline/
- "LLMs grooming or data voids?": https://www.researchgate.net/publication/396591096_LLMs_grooming_or_data_voids_LLM-powered_chatbot_references_to_Kremlin_disinformation_reflect_information_gaps_not_manipulation
- Wineburg & McGrew lateral reading research (summary and follow-ups): https://journals.sagepub.com/doi/10.1177/23328584211038937
- Deep Background / SIFT (Caulfield): https://checkplease.neocities.org/
- Lin et al., domain quality ratings: https://academic.oup.com/pnasnexus/article/2/9/pgad286/7258994 and https://github.com/hauselin/domain-quality-ratings
- Community Notes effect on reposts: https://www.pnas.org/doi/10.1073/pnas.2503413122 and https://www.nature.com/articles/s41467-026-72597-0
- Community Notes data download: https://communitynotes.x.com/guide/en/under-the-hood/download-data
- Google Fact Check Tools API: https://developers.google.com/fact-check/tools/api
- Poynter on ClaimReview snippet removal: https://www.poynter.org/ifcn/2025/google-claimreview-fact-checks-snippets-removed/
- AVeriTeC 2025 shared task: https://www.researchgate.net/publication/394270369_The_2nd_Automated_Verification_of_Textual_Claims_AVeriTeC_Shared_Task_Open-weights_Reproducible_and_Efficient_Systems
- CheckFirst pravda-network data: https://github.com/CheckFirstHQ/pravda-network and dashboard https://portal-kombat.com/
- EUvsDisinfo database: https://euvsdisinfo.eu/disinformation-cases/
- StopFake: https://www.stopfake.org/en/main/ ; VoxCheck: https://voxcheck.voxukraine.org/home-eng.html
- InVID/WeVerify plug-in: https://www.invid-project.eu/tools-and-services/invid-verification-plugin/
- Loki / OpenFactVerification: https://github.com/Libr-AI ; OpenFactCheck: https://github.com/mbzuai-nlp/openfactcheck ; Veracity: https://arxiv.org/abs/2506.15794 ; SAFE: https://github.com/google-deepmind/long-form-factuality ; FActScore: https://github.com/shmsw25/FActScore
