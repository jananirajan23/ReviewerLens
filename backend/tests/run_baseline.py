"""
Phase -1 Baseline Extraction Script.

Runs the actual extractors against the sample PDF text (from the uploaded
literature-survey-test-report) and prints results for documentation.

Run from backend/ directory:
    python tests/run_baseline.py
"""
import io
import fitz
from app.services.pdf_ingestion import extract_document
from app.services.section_identifier import identify_literature_section
from app.services.project_context_extractor import extract_project_context
from app.api.agent1 import _extract_references

# ── Reconstruct sample PDF text from the uploaded document ───────────────────
# Source: literature-survey-test-report (5-page PDF uploaded for Phase -1)
# Heading style observed: plain bold headings on their own lines,
# no section numbers in the uploaded sample.

SAMPLE_TEXT_P1 = (
    "Title\n"
    "Fake News Detection Using Deep Learning: A Hybrid Text-Metadata Approach\n"
    "A Project Report Submitted in Partial Fulfilment of the Requirements for the "
    "Degree of Bachelor of Technology in Computer Science and Engineering\n\n"
    "Problem Statement\n"
    "The rapid growth of social media platforms has made it possible for unverified "
    "and misleading information to spread at a scale and speed that traditional "
    "fact-checking mechanisms cannot match. Fake news articles are often designed "
    "to mimic the linguistic style of legitimate journalism, which makes manual "
    "verification slow, labour-intensive, and difficult to scale. Existing automated "
    "approaches frequently rely on either the textual content of an article or the "
    "metadata surrounding its propagation (such as publisher history or social "
    "engagement patterns), but rarely combine both signals in a unified, "
    "interpretable framework. This creates a gap between detection accuracy and "
    "real-world deployability, particularly when articles are short, satirical, or "
    "come from previously unseen sources. This project addresses the problem of "
    "building an automated system that can classify news articles as credible or "
    "fake by jointly modelling textual content and publisher/source-level metadata.\n\n"
    "Objectives\n"
    "1. To review existing deep learning approaches for automated fake news "
    "detection and identify their strengths and limitations.\n"
    "2. To design a hybrid neural architecture that combines textual embeddings "
    "with source-level and propagation-based metadata features.\n"
    "3. To evaluate the proposed architecture on publicly available benchmark "
    "datasets and compare its performance against existing baseline models.\n"
    "4. To analyse the robustness of the proposed model on short-form and "
    "satirical news content, which is a known weakness of purely text-based "
    "classifiers.\n"
    "5. To identify open research gaps in the current literature that motivate "
    "the proposed approach.\n\n"
    "Proposed Approach\n"
    "The proposed system follows a two-branch architecture. The first branch "
    "processes the textual content of a news article using a transformer-based "
    "encoder to generate a contextual embedding of the headline and body text. "
    "The second branch encodes structured metadata, including publisher credibility "
    "history, article recency, and early-stage social sharing statistics, using a "
    "shallow feed-forward network. The two resulting representations are "
    "concatenated and passed"
)

SAMPLE_TEXT_P2 = (
    "through a fusion layer followed by a binary classification head that outputs "
    "a credibility score. The model is trained using a weighted cross-entropy loss "
    "to address class imbalance commonly observed in fake news datasets. The "
    "approach is designed to remain effective even when only limited propagation "
    "history is available at the time of classification, which is critical for "
    "early detection scenarios.\n\n"
    "Literature Survey\n"
    "Early work on automated fake news detection focused primarily on hand-crafted "
    "linguistic features combined with classical machine learning classifiers. "
    "Wang [1] introduced the LIAR dataset, consisting of over twelve thousand short "
    "political statements labelled across six degrees of truthfulness, and "
    "benchmarked several surface-level and neural baselines, including "
    "convolutional and recurrent networks, showing that short statements are "
    "considerably harder to classify accurately than full-length articles due to "
    "the limited context available. This dataset has since become one of the most "
    "widely used benchmarks in the field, and its fine-grained labelling scheme is "
    "frequently cited as both a strength and a source of noise, since annotator "
    "disagreement across six classes is non-trivial.\n\n"
    "Shu et al. [2] provided a broad data-mining perspective on the fake news "
    "detection problem, surveying feature categories drawn from news content, user "
    "profiles, propagation patterns, and social context. Their work highlighted "
    "that content-only approaches tend to struggle against adversarially written "
    "fake news that closely mimics journalistic style, while purely social-context "
    "approaches suffer when an article has not yet propagated widely enough to "
    "generate meaningful signal. This observation directly motivates hybrid "
    "architectures that combine both content and context signals, an approach that "
    "later works, including Ruchansky et al. [3], attempted to operationalise.\n\n"
    "Ruchansky et al. [3] proposed CSI, a hybrid deep learning model that jointly "
    "captures the temporal pattern of user engagement using a recurrent component, "
    "the behaviour of individual users through a scoring component, and the textual "
    "content of the article itself. Evaluated on Twitter and Weibo datasets, CSI "
    "outperformed purely content-based or purely propagation-based baselines, "
    "demonstrating the empirical benefit of fusing multiple signal types. However, "
    "the model's reliance on a sufficiently long user-engagement history limits its "
    "applicability in early-detection settings."
)

SAMPLE_TEXT_P3 = (
    "Ma et al. [4] were among the first to apply recurrent neural networks to "
    "rumour detection on microblogging platforms, modelling the sequence of posts "
    "related to an event as a time series and using an RNN to capture how "
    "linguistic cues evolve as a rumour spreads. Their results on Twitter and "
    "Weibo datasets showed clear improvements over feature-engineered SVM "
    "baselines, but the approach depends heavily on the availability of a coherent "
    "conversational thread.\n\n"
    "Yang et al. [5] proposed TI-CNN, a convolutional architecture that jointly "
    "embeds textual and visual (image) features extracted from a news article. "
    "While TI-CNN demonstrated the value of multimodal fusion, its evaluation was "
    "restricted to datasets where accompanying images were consistently available.\n\n"
    "Popat et al. [6] introduced DeClarE, a model that incorporates external "
    "evidence retrieved from the web alongside article-level features, using an "
    "attention mechanism to weigh evidence snippets by their relevance to the claim "
    "under evaluation. A notable limitation is DeClarE's dependency on real-time "
    "access to a search index.\n\n"
    "Perez-Rosas et al. [7] focused on linguistically-motivated feature "
    "engineering, combining n-gram, syntactic, and psycholinguistic features with "
    "an SVM classifier across two newly constructed datasets. Their cross-domain "
    "experiments revealed a significant drop in accuracy when a classifier trained "
    "on one domain was applied to another.\n\n"
    "Karimi et al. [8] proposed a multi-source, multi-class fake news detection "
    "framework that aggregates information from multiple fact-checking and news "
    "outlets using a hierarchical attention network."
)

SAMPLE_TEXT_P4 = (
    "Kaliyar et al. [9] presented FakeBERT, which combines a pre-trained BERT "
    "encoder with parallel convolutional blocks of varying kernel sizes to capture "
    "n-gram-like local features on top of contextual embeddings. FakeBERT reported "
    "strong accuracy improvements over earlier CNN and LSTM baselines on a Kaggle "
    "fake news dataset.\n\n"
    "Zhou and Zafarani [10] contributed a comprehensive survey that organises the "
    "fake news detection literature along four dimensions: the false knowledge "
    "conveyed, the writing style used to convey it, the propagation patterns it "
    "exhibits, and the credibility of the source publishing it.\n\n"
    "Bahad et al. [11] evaluated a bidirectional LSTM architecture against "
    "traditional machine learning classifiers, reporting that the Bi-LSTM model "
    "achieved higher accuracy by capturing long-range dependencies in article text. "
    "Their study used only word-level embeddings without any metadata or "
    "source-level signal.\n\n"
    "Finally, Zhang et al. [12] proposed an explainable fake news detection "
    "framework based on graph neural networks that model the relationships between "
    "news articles, publishers, and topics as a heterogeneous graph.\n\n"
    "Research Gap\n"
    "The literature reviewed above reveals a consistent pattern: approaches that "
    "rely on propagation history or social engagement signals (Ruchansky et al. "
    "[3]; Ma et al. [4]; Zhang et al. [12]) achieve strong performance but degrade "
    "significantly in early-detection or cold-start scenarios where little to no "
    "propagation data is yet available. Conversely, approaches that rely purely on "
    "textual or linguistic features (Wang [1]; Perez-Rosas et al. [7]; Kaliyar et "
    "al. [9]; Bahad et al. [11]) do not require propagation history but generalise "
    "poorly across domains. As explicitly noted by Zhou and Zafarani [10], very few "
    "existing models jointly combine textual content, source-level credibility, and "
    "early-stage metadata within a single trainable architecture that remains "
    "effective when propagation history is minimal. This project identifies this "
    "specific gap -- the absence of a hybrid, early-detection-capable model that "
    "fuses textual and source/metadata signals without depending on extended "
    "propagation history -- as the central research gap that the proposed approach "
    "is designed to address.\n\n"
    "References\n"
    "[1] Wang, W. Y. (2017). Liar, Liar Pants on Fire: A New Benchmark Dataset "
    "for Fake News Detection. In Proceedings of the 55th Annual Meeting of the "
    "Association for Computational Linguistics (Volume 2: Short Papers), pp. "
    "422-426. Association for Computational Linguistics.\n\n"
    "[2] Shu, K., Sliva, A., Wang, S., Tang, J., and Liu, H. (2017). Fake News "
    "Detection on Social Media: A Data Mining Perspective. ACM SIGKDD Explorations "
    "Newsletter, 19(1), 22-36.\n\n"
    "[3] Ruchansky, N., Seo, S., and Liu, Y. (2017). CSI: A Hybrid Deep Model for "
    "Fake News Detection. In Proceedings of the 2017 ACM Conference on Information "
    "and Knowledge Management (CIKM), pp. 797-806.\n\n"
    "[4] Ma, J., Gao, W., Mitra, P., Kwon, S., Jansen, B. J., Wong, K. F., and "
    "Cha, M. (2016). Detecting Rumors from Microblogs with Recurrent Neural "
    "Networks. In Proceedings of the 25th International Joint Conference on "
    "Artificial Intelligence (IJCAI), pp. 3818-3824.\n\n"
    "[5] Yang, Y., Zheng, L., Zhang, J., Cui, Q., Li, Z., and Yu, P. S. (2018). "
    "TI-CNN: Convolutional Neural Networks for Fake News Detection. arXiv preprint, "
    "Cornell University."
)

SAMPLE_TEXT_P5 = (
    "[6] Popat, K., Mukherjee, S., Yates, A., and Weikum, G. (2018). DeClarE: "
    "Debunking Fake News and False Claims using Evidence-Aware Deep Learning. In "
    "Proceedings of the 2018 Conference on Empirical Methods in Natural Language "
    "Processing (EMNLP), pp. 22-32.\n\n"
    "[7] Perez-Rosas, V., Kleinberg, B., Lefevre, A., and Mihalcea, R. (2018). "
    "Automatic Detection of Fake News. In Proceedings of the 27th International "
    "Conference on Computational Linguistics (COLING), pp. 3391-3401.\n\n"
    "[8] Karimi, H., Roy, P., Saba-Sadiya, S., and Tang, J. (2018). Multi-Source "
    "Multi-Class Fake News Detection. In Proceedings of the 27th International "
    "Conference on Computational Linguistics (COLING), pp. 1546-1557.\n\n"
    "[9] Kaliyar, R. K., Goswami, A., and Narang, P. (2021). FakeBERT: Fake News "
    "Detection in Social Media with a BERT-Based Deep Learning Approach. Multimedia "
    "Tools and Applications, 80(8), 11765-11788.\n\n"
    "[10] Zhou, X., and Zafarani, R. (2020). A Survey of Fake News: Fundamental "
    "Theories, Detection Methods, and Opportunities. ACM Computing Surveys, 53(5), "
    "Article 109.\n\n"
    "[11] Bahad, P., Saxena, P., and Kamal, R. (2019). Fake News Detection using "
    "Bi-directional LSTM-Recurrent Neural Network. Procedia Computer Science, 165, "
    "74-82.\n\n"
    "[12] Zhang, X., Cao, J., Li, X., Sheng, Q., Zhong, L., and Shu, K. (2020). "
    "Mining Dual Emotion for Fake News Detection. In Proceedings of the Web "
    "Conference 2021 (WWW 21), pp. 3465-3476."
)

PAGES = [SAMPLE_TEXT_P1, SAMPLE_TEXT_P2, SAMPLE_TEXT_P3, SAMPLE_TEXT_P4, SAMPLE_TEXT_P5]


def build_pdf(pages: list) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((50, 50), text, fontsize=9)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def run_baseline():
    print("=" * 70)
    print("PHASE -1 BASELINE EXTRACTION RESULTS")
    print("Source: literature-survey-test-report (uploaded sample PDF)")
    print("=" * 70)

    pdf_bytes = build_pdf(PAGES)
    doc = extract_document(pdf_bytes, "sample.pdf")

    print(f"\n[PDF INGESTION]")
    print(f"  Pages:  {doc.page_count}")
    print(f"  Status: {doc.extraction_metadata.extraction_status}")
    print(f"  Chars:  {doc.extraction_metadata.total_char_count}")

    # ── Section identifier ────────────────────────────────────────────────────
    section = identify_literature_section(doc)
    print(f"\n[SECTION IDENTIFIER — Literature Survey]")
    print(f"  Status:       {section.status}")
    print(f"  Heading:      {section.heading_found!r}")
    print(f"  Start page:   {section.start_page}")
    print(f"  Text length:  {len(section.section_text) if section.section_text else 0}")
    if section.section_text:
        print(f"  First 120:    {section.section_text[:120]!r}")
        # Check: does section text bleed into Research Gap?
        has_rg = "research gap" in (section.section_text or "").lower()
        has_refs = section.section_text and section.section_text.strip().lower().count("[1]") > 0
        print(f"  Contains 'Research Gap': {has_rg}  (boundary bleed check)")
        print(f"  Contains '[1]' (refs bleed): {has_refs}")

    # ── Project context ───────────────────────────────────────────────────────
    ctx = extract_project_context(doc)
    print(f"\n[PROJECT CONTEXT]")

    print(f"  Title:")
    print(f"    status: {ctx.title.status}")
    print(f"    value:  {ctx.title.value!r}")

    print(f"  Problem Statement:")
    print(f"    status: {ctx.problem_statement.status}")
    v = ctx.problem_statement.value or ""
    print(f"    length: {len(v)}")
    print(f"    first100: {v[:100]!r}")
    # Boundary check: does it bleed into Objectives?
    bleed = "objectives" in v.lower() or "to review" in v.lower()
    print(f"    Bleeds into Objectives: {bleed}")

    print(f"  Objectives:")
    print(f"    count: {len(ctx.objectives)}")
    for i, o in enumerate(ctx.objectives):
        print(f"    [{i+1}] {o.status} | {o.value!r}")
    # Check: do objectives bleed into Proposed Approach?
    all_obj_text = " ".join(o.value or "" for o in ctx.objectives).lower()
    bleed_approach = "two-branch" in all_obj_text or "transformer" in all_obj_text
    print(f"    Bleeds into Proposed Approach: {bleed_approach}")

    print(f"  Proposed Approach:")
    print(f"    status: {ctx.proposed_approach.status}")
    ap = ctx.proposed_approach.value or ""
    print(f"    length: {len(ap)}")
    print(f"    first100: {ap[:100]!r}")
    bleed_lit = "literature survey" in ap.lower() or "wang [1]" in ap.lower()
    print(f"    Bleeds into Literature Survey: {bleed_lit}")

    # ── References ────────────────────────────────────────────────────────────
    refs = _extract_references(doc.extracted_text)
    print(f"\n[REFERENCES]")
    print(f"  Count: {len(refs)}")
    for r in refs:
        print(f"  [{r.index}] {r.raw_text[:80]!r}")

    # ── Research Gap (NOT YET EXTRACTED — document baseline) ─────────────────
    print(f"\n[RESEARCH GAP]")
    print(f"  Status: NOT EXTRACTED (no first-class extractor exists yet)")
    # Verify the text IS present in the document
    rg_present = "research gap" in doc.extracted_text.lower()
    rg_idx = doc.extracted_text.lower().find("research gap\n")
    print(f"  Present in doc.extracted_text: {rg_present}")
    if rg_idx >= 0:
        snippet = doc.extracted_text[rg_idx:rg_idx+200]
        print(f"  Location snippet: {snippet[:150]!r}")

    print("\n" + "=" * 70)
    print("BASELINE COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    run_baseline()
