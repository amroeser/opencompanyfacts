import numpy as np

from app.trends import grams, sign_test, snippet, themes

STOP = frozenset({"the", "of", "and", "in", "we", "our", "die", "der", "und"})


def test_phrases_stay_inside_a_sentence_and_skip_function_words_at_the_edges():
    g = set(grams("We expand our use of generative AI. Tariffs rose.", STOP))
    assert {"generative", "generative ai", "use of generative", "ai", "tariffs", "tariffs rose"} <= g
    assert "ai tariffs" not in g                     # never across a sentence break
    assert "of generative" not in g and "our use" not in g


def test_phrase_spans_point_at_the_text():
    text = "Wir investieren in Künstliche Intelligenz."
    hits = {k: (a, b) for k, a, b in grams(text, STOP, spans=True)}
    a, b = hits["künstliche intelligenz"]
    assert text[a:b] == "Künstliche Intelligenz"


def test_sign_test():
    assert sign_test(0, 0) == 1.0
    assert sign_test(10, 0) < 0.01
    assert sign_test(5, 5) == 1.0


def test_snippet_is_the_sentence():
    text = "First sentence. We expect tariffs to weigh on margins. Last one."
    s, off = snippet(text, text.index("tariffs"), text.index("tariffs") + 7)
    assert s == "We expect tariffs to weigh on margins."
    assert text[off:].startswith("We expect")


def test_themes_join_sub_phrases_and_synonyms_but_not_unrelated():
    phrases = ["generative ai", "generative", "tariffs", "zölle"]
    comp = [{1, 2, 3, 4}, {1, 2, 3, 4, 5}, {7, 8, 9}, {10, 11}]
    v = np.array([[1, 0, 0], [0.9, 0.43, 0], [0, 0, 1], [0, 0.1, 0.99]], dtype=np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    groups = sorted(sorted(g) for g in themes(phrases, comp, v))
    assert groups == [[0, 1], [2, 3]]


def test_fdr_and_qvalues():
    from app.trends import fdr, qvalues
    p = np.array([0.001, 0.008, 0.039, 0.041, 0.6])
    assert fdr(p).tolist() == [True, True, False, False, False]
    q = qvalues(p.tolist())
    assert q[0] == 0.005 and abs(q[1] - 0.02) < 1e-9 and q[4] == 0.6


def test_a_word_every_growing_report_takes_up_is_not_a_trend_but_a_topic_beyond_that_is():
    from app.trends import beyond_baseline, pair_rates, z_test
    # 40 companies; each report doubles its vocabulary of common words (0..19 -> 0..39); phrase 40 is a real new topic
    bins = np.zeros(41, dtype=np.int64)
    size = np.array([41])
    idx, pairs, rates = {}, [], {}
    for c in range(40):
        prev = np.arange(20)
        now = np.concatenate([np.arange(40), [40]]) if c < 30 else np.arange(40)
        idx[2 * c], idx[2 * c + 1] = now, prev
        pairs.append((2 * c, 2 * c + 1))
        rates[(2 * c, 2 * c + 1)] = pair_rates(now, prev, bins, size)
    gained, lost, exp, var = beyond_baseline(pairs, idx, rates, bins, size, 41)
    p = z_test(gained - lost, exp, var)
    assert gained[25] == 40 and p[25] > 0.05      # every report took it up: that is how the reports grew, not a trend
    assert gained[40] == 30                        # 30 of 40 took up the new topic ...
    assert gained[40] - lost[40] < exp[40] + 1     # ... which still is about what this vocabulary growth predicts


def test_a_topic_taken_up_by_reports_that_otherwise_kept_their_words_is_a_trend():
    from app.trends import beyond_baseline, pair_rates, z_test
    bins = np.zeros(41, dtype=np.int64)
    size = np.array([41])
    idx, pairs, rates = {}, [], {}
    for c in range(40):
        prev = np.arange(30)
        now = np.concatenate([np.arange(30), [40]]) if c < 12 else np.arange(30)
        idx[2 * c], idx[2 * c + 1] = now, prev
        pairs.append((2 * c, 2 * c + 1))
        rates[(2 * c, 2 * c + 1)] = pair_rates(now, prev, bins, size)
    gained, lost, exp, var = beyond_baseline(pairs, idx, rates, bins, size, 41)
    p = z_test(gained - lost, exp, var)
    assert gained[40] == 12 and exp[40] < 2 and p[40] < 0.001


def test_dispersion_scales_up_a_class_whose_changes_spread_more_than_binomial():
    from app.trends import dispersion
    net = np.array([4.0, -4.0, 4.0, -4.0, 0.1, -0.1])
    exp = np.zeros(6)
    var = np.ones(6)
    bins = np.array([0, 0, 0, 0, 1, 1])
    phi = dispersion(net, exp, var, bins, np.ones(6, dtype=bool))
    assert phi[0] == 16.0 and phi[4] == 1.0          # never below the binomial spread


def test_lens_puts_a_theme_with_the_texts_it_resembles():
    from app.trends import lens
    reg = np.array([[1, 0, 0], [0.9, 0.1, 0]], dtype=np.float32)
    news = np.array([[0, 1, 0], [0, 0.9, 0.1]], dtype=np.float32)
    themes = np.array([[0.95, 0.05, 0], [0.1, 0.95, 0]], dtype=np.float32)
    r, n = lens(themes, reg, news, k=2)
    assert r[0] > n[0] and n[1] > r[1]


def test_a_long_run_of_new_passages_is_a_new_chapter_a_new_paragraph_is_not():
    from app.trends import new_chapters
    prev = np.eye(4, dtype=np.float32)
    old = np.array([1, 0, 0, 0], dtype=np.float32)
    new = np.array([0, 0, 0, 1], dtype=np.float32) * 0.5 + np.array([0, 0.5, 0, 0], dtype=np.float32)
    new /= np.linalg.norm(new)
    now = np.stack([old] * 3 + [new] * 12 + [old] + [new] * 2)
    flags = new_chapters(now, prev, ["f"] * len(now))
    assert flags[3:15] == [True] * 12 and not any(flags[:3]) and flags[15:] == [False] * 3


def test_capitalised_share():
    from collections import Counter

    from app.trends import capitalised_share
    assert capitalised_share(Counter({"Iran": 9, "iran": 1})) == 0.9
    assert capitalised_share(Counter({"broken": 9, "Broken": 1})) == 0.1


def test_kmeans_finds_separate_groups():
    from app.trends.topics import kmeans
    rng = np.random.default_rng(1)
    centres = np.eye(8, dtype=np.float32)[:3]
    x = np.concatenate([c + 0.05 * rng.standard_normal((50, 8)).astype(np.float32) for c in centres])
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    assign, sim, _ = kmeans(x, 3)
    assert len({int(assign[i * 50]) for i in range(3)}) == 3
    assert all(len(set(assign[i * 50:(i + 1) * 50].tolist())) == 1 for i in range(3))
    assert sim.min() > 0.8


def test_distinguishing_phrases_set_a_topic_apart():
    from collections import Counter

    from app.trends.topics import distinguishing
    counts = {0: Counter({1: 10, 2: 9, 3: 4}), 1: Counter({1: 10, 4: 8}), 2: Counter({1: 9, 5: 7})}
    docs = Counter({0: 10, 1: 10, 2: 10})
    top = distinguishing(counts, docs, 3)
    assert top[0][0][0] == 2          # named by many in topic 0 and nowhere else
    assert 1 not in [h for h, _ in top[0]]   # named in every topic: sets none apart


def test_tidy_and_label():
    from app.trends.topics import label_of, tidy
    kw = tidy([("tariffs", 3), ("US tariffs", 2.9), ("trade policy", 2), ("tariff", 1.9)])
    assert kw == ["tariffs", "trade policy"]
    assert label_of(["tariffs", "trade policy"]) == "Trade policy"
    assert label_of(["ai"]) == "Ai"


def test_name_signature_ignores_order():
    from app.trends.names import prompt, signature
    assert signature(["b", "A", "c"]) == signature(["a", "c", "b"])
    assert "Key phrases: x, y" in prompt(["x", "y"], ["One sentence."])


def test_a_model_name_starts_with_a_capital_and_keeps_its_kind():
    from app.trends.names import tidy
    d = tidy({"name_en": " ai ethics and risks.", "name_de": "zölle  und Handelspolitik", "summary_en": "a\n b",
              "summary_de": "c", "kind": "business"})
    assert (d["name_en"], d["name_de"], d["summary_en"], d["kind"]) == ("Ai ethics and risks", "Zölle und Handelspolitik", "a b", "business")


def test_the_watchlist_leaves_out_rises_that_are_likely_noise():
    from app.report_pdf.trends import watch_list
    rows = [{"id": 1, "label": "a", "panel": 9, "gained": 9, "lost": 1, "q_value": 0.1},
            {"id": 2, "label": "b", "panel": 9, "gained": 12, "lost": 1, "q_value": 0.9}]
    assert [t["id"] for t in watch_list(rows, [], 3)] == [1]


def test_robust_dispersion_is_not_inflated_by_many_real_moves():
    from app.trends import dispersion, robust_dispersion
    rng = np.random.default_rng(0)
    n = 200
    exp = np.zeros(n)
    var = np.ones(n) * 4
    net = rng.normal(0, 2, n)
    net[:60] += 15                       # a wave: 60 topics really move
    bins = np.zeros(n, dtype=np.int64)
    mask = np.ones(n, dtype=bool)
    assert robust_dispersion(net, exp, var, bins, mask)[0] < 3 < 10 < dispersion(net, exp, var, bins, mask)[0]


def test_comparable_pairs_drop_reports_read_differently():
    from app.trends import comparable
    r = np.array([1.0, 1.1, 0.9, 1.2, 0.85, 1.05, 0.95, 4.0, 0.2])
    assert comparable(r).tolist() == [True] * 7 + [False, False]


def test_label_avoids_codes():
    from app.trends.topics import label_of
    assert label_of(["S1-9", "weiblich", "befristete Verträge"]) == "Befristete Verträge"


def test_long_sentence_is_cut_at_words_with_ellipses():
    text = "Intro. " + " ".join(["word"] * 60) + " tariffs " + " ".join(["more"] * 60) + ". End."
    s, _ = snippet(text, text.index("tariffs"), text.index("tariffs") + 7, width=120)
    assert s.startswith("…word") and s.endswith("more…") and "tariffs" in s


def test_clean_quote():
    from app.trends.topics import clean_quote
    assert clean_quote("-- page 63 -->  Durch das Investment") == "Durch das Investment"
    assert clean_quote("der Entwicklung der Mieten") == "…der Entwicklung der Mieten"
    assert clean_quote("<!-- page 2 --> We expect") == "We expect"


def test_language_centring_brings_the_same_subject_together_across_languages():
    from app.trends.topics import language_centred
    de, en = np.array([1, 0, 0, 0], dtype=np.float32), np.array([0, 1, 0, 0], dtype=np.float32)
    a, b = np.array([0, 0, 1, 0], dtype=np.float32), np.array([0, 0, 0, 1], dtype=np.float32)
    rows = [de + a, de + b, en + a, en + b] * 50
    x = np.stack(rows)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    langs = np.array(["de", "de", "en", "en"] * 50)
    c = language_centred(x, langs)
    assert float(c[0] @ c[2]) > 0.99 and float(c[0] @ c[1]) < 0      # subject a in German = subject a in English


def test_nearest_assigns_the_left_out_rows():
    from app.trends.topics import nearest
    x = np.array([[1, 0], [0.9, 0.1], [0, 1], [0.1, 0.9], [0.8, 0.2]], dtype=np.float32)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    assign, sim, cent = nearest(x, np.array([5, 5, 7, 7, -1]))
    assert assign.tolist() == [0, 0, 1, 1, 0] and len(cent) == 2 and sim.min() > 0.9


def test_label_skips_company_names_fragments_and_german_lower_case_words():
    from app.trends.topics import company_words, label_of
    firms = company_words(["Mercedes-Benz Group AG", "Krones AG", "BASF SE", "Siemens AG", "Volkswagen AG", "Apple Inc."] * 1)
    assert "krones" in firms[0] and "ag" in firms[1]
    assert label_of(["Krones AG", "bottling", "Abfüllanlagen"], firms) == "Bottling"
    assert label_of(["Control - Integrated Framework", "COSO"], firms) == "Control - Integrated Framework"
    assert label_of(["Bietet Krones", "Getränkeindustrie"], firms) == "Getränkeindustrie"
    assert label_of(["dürfte", "Konjunktur", "Prognose"], firms, german=True) == "Konjunktur"
    assert label_of(["therapy", "Adults"], firms) == "Therapy"           # English: lower case is a noun as well
    assert label_of(["tätig, finanziert", "Forschung und Entwicklung"], firms) == "Forschung und Entwicklung"
    assert label_of(["ore", "scrap"], firms, german=True) == "Ore"      # nothing passes: the best phrase stays


def test_an_ordinary_word_beginning_a_company_name_is_no_brand():
    from app.trends.topics import company_words, label_of
    firms = company_words(["Control4 Corp", "Control Systems Inc", "Krones AG"] + ["X Inc"] * 300,
                          ["We control costs. Internal control matters. Krones builds lines. Krones grew."])
    assert "control" not in firms[0] and "krones" in firms[0]
    assert label_of(["Control Systems", "audit"], firms) == "Control Systems"


def test_clean_quote_drops_page_furniture_of_converted_filings():
    from app.trends.topics import clean_quote
    assert clean_quote("239 --- ##### Table of Contents Gender As of March 23, 2023, Cemex, S.") == "Gender As of March 23, 2023, Cemex, S."
    assert clean_quote("--- Table of Contentsdecisions that impact pricing.") == "…decisions that impact pricing."
    assert clean_quote("…Table of Contents | | | as national campaigns") == "…as national campaigns"
    assert clean_quote("| | | --- | --- | --- | Recent Developments In 2026 we agreed.") == "Recent Developments In 2026 we agreed."
    assert clean_quote("Revenue | 12 | rose.") == "Revenue | 12 | rose."
    assert clean_quote("Third parties whose 47Table of Contentsservices we rely on") == "Third parties whose services we rely on"


def test_a_window_trend_is_a_rise_beyond_the_drift_of_all_topics():
    from app.trends.window import binom_p, drift, significant
    r0 = drift([(60, 40), (6, 4), (30, 20)])            # reports grew: 60 % of all changes are starts
    assert abs(r0 - 0.6) < 1e-9
    assert binom_p(6, 4, r0) > 0.5                       # 6 of 10 is just the drift
    assert binom_p(40, 2, r0) < 1e-6                     # 40 of 42 is not
    assert significant(40, 2, (2 * r0 - 1) * 42, 500, 1e-5)
    assert not significant(5, 1, (2 * r0 - 1) * 6, 500, 1e-5)           # under 3 companies beyond the drift
    assert significant(2, 30, (2 * r0 - 1) * 32, 500, 1e-5, fading=True)


def test_the_cluster_test_counts_an_industry_moving_together_as_one():
    import numpy as np
    from app.trends.window import sign_flip_p
    rng = np.random.default_rng(1)
    # one topic, 40 companies taking it up: as 40 independent clusters it is clear, as 2 industry groups it is not
    many = sign_flip_p(np.ones((40, 1)), rng)[0]
    two = sign_flip_p(np.array([[20.0], [20.0]]), rng)[0]
    assert many < 0.001 and two == 0.5


def test_bh_rows_matches_the_scalar_version():
    import numpy as np
    from app.trends import qvalues
    from app.trends.window import bh_rows
    p = [0.001, 0.2, 0.03, 0.04, 0.5]
    assert np.allclose(bh_rows(np.array([p]))[0], qvalues(p))


def test_a_broad_rise_is_stable_and_a_rise_from_one_group_is_not():
    import numpy as np
    from app.trends.window import stability
    rng = np.random.default_rng(2)
    C = 20
    Gc = np.zeros((C, 3))
    Lc = np.zeros((C, 3))
    Gc[:, 0] = 3                    # topic 0: every group takes it up
    Gc[0, 1] = 60                   # topic 1: one group only
    Gc[:, 2] = 1                    # topic 2: background drift
    Lc[:, 2] = 1
    s = stability(Gc, Lc, np.array([1, 1, 1]), rng)
    assert s[0] > 0.9 and s[1] < s[0]


def test_the_request_language_comes_from_lang_then_accept_language():
    from app.i18n import from_request
    assert from_request("lang=de", "en-US") == "de"
    assert from_request("", "de-DE,de;q=0.9,en;q=0.8") == "de"
    assert from_request("", "en-GB,de;q=0.5") == "en"
    assert from_request("lang=xx", None) == "en"
