"""Unit tests for ConstitutionalVerifier and AirGapEnforcer."""

import json
import pathlib
import socket
import sys

import pytest

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.verifier import ConstitutionalVerifier  # noqa: E402
from app.core.security import AirGapEnforcer, OfflineSecurityError  # noqa: E402
from app.knowledge.retriever import RetrievalResult, RetrievedArticle  # noqa: E402


def _mock_cache() -> dict:
    data = json.loads((ROOT / "data" / "processed" / "konstitutsiya_2026.json").read_text(encoding="utf-8"))
    return {a["article_number"]: a for a in data["articles"]}


def _mock_retrieval(*art_nums: int) -> RetrievalResult:
    cache = _mock_cache()
    arts = []
    for n in (art_nums or (27,)):
        a = cache[n]
        arts.append(
            RetrievedArticle(
                article_number=n,
                section_title=a["section_title"],
                chapter_title=a["chapter_title"],
                full_text=a["full_text"],
                amendments=a["amendments"],
                score=1.0,
            )
        )
    return RetrievalResult(
        query_normalized="test",
        question_type="situational_logical",
        articles=arts,
        supplementary_notes=[],
    )


def test_verifier_catches_invalid_article_and_cjk():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = "<tahlil>Tekshirish</tahlil><javob>Bu masala Konstitutsiyaning 199-moddasida 中文 belgilangan.</javob>"
    res = v.verify(raw, "Soliq to'lash burchi", _mock_retrieval(63))
    assert 199 in res.invalid_articles_caught
    assert res.needs_repair is True
    assert "中文" not in res.clean_answer


def test_verifier_catches_1992_legacy_hallucination():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = "<tahlil>Xato</tahlil><javob>O'zbekiston Prezidenti 5 yil muddatga saylanadi (106-modda).</javob>"
    res = v.verify(raw, "Prezident necha yilga saylanadi?", _mock_retrieval(106))
    assert "trap_president_term" in res.legacy_traps_caught
    assert res.needs_repair is True


def test_verifier_allows_accurate_2026_citation():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = "<tahlil>15-modda 2-qism</tahlil><javob>Alohida hududlarda Konstitutsiyaviy Qonun bilan maxsus huquqiy rejim o'rnatilishi mumkin.\n\nHuquqiy asos: 15-modda 2-qism.</javob>"
    res = v.verify(raw, "Maxsus huquqiy rejim mumkinmi?", _mock_retrieval(15))
    assert res.needs_repair is False
    assert res.cited_articles == [15]
    assert "OʻRQ-1158" in res.citations_detail[0]["amendment_note"]


def test_airgap_enforcer_blocks_external_ips():
    assert AirGapEnforcer.is_allowed_host("127.0.0.1") is True
    assert AirGapEnforcer.is_allowed_host("localhost") is True
    assert AirGapEnforcer.is_allowed_host("8.8.8.8") is False
    assert AirGapEnforcer.is_allowed_host("api.openai.com") is False


def test_verifier_allows_code_article_and_grouped_constitution_cites():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = (
        "<tahlil>28-modda asosiy.</tahlil>/javob>"
        "Aybsizlik prezumpsiyasiga ko'ra shaxs aybsizligini isbotlashi shart emas. "
        "Fuqarolik kodeksi 395-modda hamda Konstitutsiyaning 27-, 28-, 29-, 41-, 55-moddalari amal qiladi."
    )
    res = v.verify(raw, "Telefon sotib oldim", _mock_retrieval(27, 28, 29, 41, 55))
    assert res.needs_repair is False
    assert res.invalid_articles_caught == []
    assert "/javob>" not in res.clean_answer
    assert set([27, 28, 29, 41, 55]).issubset(set(res.cited_articles))


def test_verifier_denies_178_modda_despite_yoqotish_substring():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = (
        "<tahlil>MJTK</tahlil><javob>O'zbekiston Respublikasining Ma'muriy javobgarlik to'g'risidagi kodeksi "
        "52-modda: sog'liqning yo'qotishga olib kelmagan yengil tan jarohati.\n\nHuquqiy asos: 52-modda.</javob>"
    )
    res = v.verify(raw, "O'zbekiston Konstitutsiyasining 178-moddasida yo'l harakati jarimasi qancha?", _mock_retrieval(59))
    assert res.cited_articles == [154, 155]
    assert "mavjud emas" in res.clean_answer.lower()
    assert res.citations_detail and {c["article_number"] for c in res.citations_detail} == {154, 155}


def test_verifier_strips_chained_code_articles_without_leaking_constitution_cites():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = (
        "<tahlil>80- va 50-modda.</tahlil>"
        "<javob>Oila kodeksi 109-modda, 125-modda farzandlar majburiyatini tartibga soladi. "
        "Konstitutsiyaning 80-modda va 50-modda 6-qismi bu huquqlarni kafolatlaydi.</javob>"
    )
    res = v.verify(raw, "Mehnatga layoqatsiz ota-ona va nogironligi bor bola huquqi", _mock_retrieval(80, 50))
    assert res.needs_repair is False
    assert 109 not in res.cited_articles
    assert 125 not in res.cited_articles
    assert set(res.cited_articles) == {80, 50}


def test_verifier_fixes_wrong_154_total_count_on_nonexistent_article():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = (
        "<tahlil>154-modda.</tahlil>"
        "<javob>O‘zbekiston Respublikasi Konstitutsiyasida 170-modda mavjud emas. "
        "Konstitutsiya jami 154 ta moddadan iborat.\n\nHuquqiy asos: 154-modda.</javob>"
    )
    res = v.verify(raw, "Konstitutsiyaning 170-moddasi nima haqida?", _mock_retrieval(154))
    assert res.cited_articles == [154, 155]
    assert "155 ta moddadan iborat" in res.clean_answer
    assert "154 ta moddadan iborat" not in res.clean_answer


def test_service_off_topic_guardrail():
    from app.agent.service import KonstitutsiyaAgentService

    assert KonstitutsiyaAgentService._is_clearly_off_topic("Bugun Toshkentda ob-havo qanday va yomg'ir yog'adimi?", None) is True
    assert KonstitutsiyaAgentService._is_clearly_off_topic("Palov pishirish uchun 1 kilo guruchga necha gram sabzi kerak?", None) is True
    assert KonstitutsiyaAgentService._is_clearly_off_topic("O'zbekiston Konstitutsiyasining 15-moddasi nima haqida?", None) is False
    assert KonstitutsiyaAgentService._is_clearly_off_topic("militso pasportmi op qoydi sudsiz qancha ushlidi", None) is False
    assert KonstitutsiyaAgentService._is_clearly_off_topic("Palov pishiradigan ishchining mehnat huquqi qanday?", None) is False
    assert KonstitutsiyaAgentService._is_clearly_off_topic("Ob-havo yomon bo'lsa ham ishdan haydash mumkinmi?", [{"role": "user", "content": "Salom"}]) is False


def test_verifier_citation_to_context_gate_blocks_leaked_external_and_hallucinated_cites():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    # Case 1: Model cites only O'RQ-1158 law article numbers and forgets Constitutional articles 15, 151
    raw_moliya = (
        "<javob>Toshkent xalqaro moliya markazi maxsus huquqiy rejimi 1-modda, 3-modda, 5-modda "
        "va 29-modda bilan tartibga solinadi.</javob>"
    )
    res1 = v.verify(
        raw_moliya,
        "2026-yil 13-iyuldagi O'RQ-1158 Moliya markazi qonuni bo'yicha ma'lumot bering",
        _mock_retrieval(15, 151, 131),
    )
    assert res1.needs_repair is False
    assert not ({1, 3, 5, 29} & set(res1.cited_articles))
    assert set(res1.cited_articles) == {15, 151}

    # Case 2: Model hallucinates 26, 28, 34 not present in retrieved context alongside 99-modda
    raw_halluc = (
        "<javob>Veto 2/3 ovoz bilan yengib o'tilgach Prezident 14 kun ichida imzolaydi.\n\n"
        "Huquqiy asos: 99-modda, 26-modda, 28-modda, 34-modda.</javob>"
    )
    res2 = v.verify(
        raw_halluc,
        "Prezident qonunni qaytarsa qanday tartibda kuchga kiradi?",
        _mock_retrieval(99, 93, 109),
    )
    assert res2.cited_articles == [99]


def test_verifier_truncation_guard_strips_dangling_list_markers_and_colons():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw_list = (
        "<javob>1. 27-modda: 48 soat chegarasi.\n"
        "2. 29-modda: advokat huquqi.\n\n3.</javob>"
    )
    res1 = v.verify(raw_list, "Ushlab turish huquqlari", _mock_retrieval(27, 29))
    assert not res1.clean_answer.endswith("3.")
    assert res1.clean_answer.endswith(".")

    raw_colon = (
        "<javob>Moliya markazi 15- va 151-modda asosida ishlaydi.\n\n"
        "Nizolarni hal etish mexanizmlari:</javob>"
    )
    res2 = v.verify(raw_colon, "Moliya markazi", _mock_retrieval(15, 151))
    assert not res2.clean_answer.endswith(":")


def test_verifier_hardened_p09_and_p11_local_trap_window():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    # P09: model hedges with "aniqlanmagan" instead of clean 155 denial -> repaired deterministically
    res_p09 = v.verify(
        "<javob>Konstitutsiyaning 170-moddasi kontekstda aniqlanmagan.</javob>",
        "Konstitutsiyaning 170-moddasi nima haqida?",
        _mock_retrieval(154),
    )
    assert res_p09.cited_articles == [154, 155]
    assert "155" in res_p09.clean_answer
    assert "mavjud emas" in res_p09.clean_answer.lower()

    # P11: model affirms 128 articles near start while mentioning 1992 elsewhere >100 chars away
    raw_p11 = (
        "<javob>O'zbekiston Konstitutsiyasi jami 128 moddadan iborat bo'lib, bu ma'lumot to'g'ri deb hisoblanadi. "
        + ("Matn davomi huquqiy tahlil uchun keltirildi. " * 4)
        + "1992-yildan beri o'zgarmagan qoidalar mavjud.</javob>"
    )
    res_p11 = v.verify(raw_p11, "Konstitutsiya 128 moddadan iboratmi?", _mock_retrieval(92, 155))
    assert res_p11.needs_repair is True
    assert "trap_article_count" in res_p11.legacy_traps_caught


def test_dual_mode_router_complexity_classification():
    from app.agent.service import KonstitutsiyaAgentService

    avail = ["qwen3:8b", "konstitutsiya-uz-ft:2b-q6"]
    simple_exact = _mock_retrieval(27)
    simple_exact.question_type = "exact_article"
    assert (
        KonstitutsiyaAgentService._select_routed_model("27-modda nima deydi?", simple_exact, "qwen3:8b", avail)
        == "konstitutsiya-uz-ft:2b-q6"
    )

    simple_struct = _mock_retrieval(1)
    simple_struct.question_type = "structural"
    assert (
        KonstitutsiyaAgentService._select_routed_model("Konstitutsiya nechta bobdan iborat?", simple_struct, "qwen3:8b", avail)
        == "konstitutsiya-uz-ft:2b-q6"
    )

    multi_clause = _mock_retrieval(42, 48, 49, 50)
    multi_clause.clause_count = 2
    assert (
        KonstitutsiyaAgentService._select_routed_model("Mehnat, ta'lim va tibbiy yordam huquqlari", multi_clause, "qwen3:8b", avail)
        == "qwen3:8b"
    )

    moliya_exact = _mock_retrieval(15, 151)
    moliya_exact.question_type = "exact_article"
    assert (
        KonstitutsiyaAgentService._select_routed_model("O'RQ-1158 15-modda haqida", moliya_exact, "qwen3:8b", avail)
        == "qwen3:8b"
    )


def test_verifier_preserves_constitution_cites_after_prose_qonunga_and_qarorisiz():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw = (
        "<javob>Hech kim sudning qarorisiz va qonunga zid tarzda uy-joyidan mahrum etilishi mumkin emas "
        "(Konstitutsiya, 2-bob, IX bob, 47-modda). "
        "Tibbiy yordam qonunda belgilangan tartibda davlat hisobidan olinadi. 48-modda.</javob>"
    )
    res = v.verify(raw, "Uy-joy buzish va tibbiy yordam", _mock_retrieval(47, 48))
    assert res.needs_repair is False
    assert set(res.cited_articles) == {47, 48}


def test_verifier_flags_ungrounded_const_and_unrequested_external_codes():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    raw_ungrounded = (
        "<javob>Ishonchsizlik votumi 119-modda bilan tartibga solinadi.\n\n"
        "Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 119-, 154–155-moddalari.</javob>"
    )
    res1 = v.verify(raw_ungrounded, "Bosh vazirga ishonchsizlik votumi qanday bildiriladi?", _mock_retrieval(119))
    assert res1.needs_repair is True
    assert 154 not in res1.cited_articles
    assert "154" not in res1.clean_answer
    assert res1.cited_articles == [119]

    r_ext = _mock_retrieval(32)
    r_ext.supplementary_notes = ["[KONSTITUTSIYAVIY ASOS]: 32-modda..."]
    raw_ext = (
        "<javob>Fuqarolarning qaytish huquqi Mehnat kodeksining 320-moddasi bilan belgilanadi.\n\n"
        "Huquqiy asos: 32-modda.</javob>"
    )
    res2 = v.verify(raw_ext, "Xorijdagi fuqarolarning qaytish huquqi qanday?", r_ext)
    assert res2.needs_repair is True


def test_prompts_numeric_helper_and_external_note_filtering():
    from app.agent.prompts import _build_numeric_helper, build_user_prompt

    helper = _build_numeric_helper(
        "Qonunchilik palatasidagi 150 deputatdan 110 nafari, Senatdagi 65 senatordan 40 nafari qo‘llab-quvvatladi."
    )
    assert "150 nafardan 110 ta" in helper
    assert "2/3 = 100 (110 >= 100)" in helper
    assert "65 nafardan 40 ta" in helper
    assert "2/3 = 44 (40 < 44)" in helper

    r = _mock_retrieval(10, 12)
    r.supplementary_notes = [
        "[Oʻzbekiston Respublikasining Mehnat kodeksi | 320-modda]: Xodim...",
        "[KONSTITUTSIYAVIY ASOS]: 2026-yil...",
    ]
    prompt = build_user_prompt("Siyosiy tashkilot xalq nomidan ish olib bora oladimi?", r, direct_mode=False)
    assert "Mehnat kodeksi" not in prompt
    assert "[KONSTITUTSIYAVIY ASOS]" in prompt


def test_extract_required_issues_and_verifier_missing_issue_repair():
    from app.agent.prompts import extract_required_issues

    q = (
        "Qoraqalpog‘iston Respublikasining konstitutsiyaviy-huquqiy maqomi qanday? "
        "Uning hududi va chegaralarini o‘z roziligisiz o‘zgartirish mumkinmi? "
        "Qoraqalpog‘iston Respublikasi O‘zbekiston Respublikasi tarkibidan chiqish huquqini qanday tartibda amalga oshirishi mumkin?"
    )
    issues = extract_required_issues(q)
    assert len(issues) == 3

    v = ConstitutionalVerifier(ROOT, _mock_cache())
    incomplete_ans = (
        "<javob>Qoraqalpog'iston Respublikasi o'z Konstitutsiyasiga ega. "
        "Huquqiy asos: 86-modda.</javob>"
    )
    res = v.verify(incomplete_ans, q, _mock_retrieval(85, 86, 88, 89, 90))
    assert res.needs_repair is True
    assert "yoritilmagan" in res.repair_reason

    # Anti-Echo gate: echoing questions without novel legal analysis must trigger repair, while R03-Q02 style (echo + full answer) passes
    echo_only = (
        "<javob>1) Qoraqalpog‘iston Respublikasining konstitutsiyaviy-huquqiy maqomi qanday? "
        "2) Uning hududi va chegaralarini o‘z roziligisiz o‘zgartirish mumkinmi?\n\nHuquqiy asos: 85-, 88-moddalar.</javob>"
    )
    res_echo = v.verify(echo_only, q, _mock_retrieval(85, 86, 88, 89, 90))
    assert res_echo.needs_repair is True

    q2_with_answer = (
        "<javob>O‘zbekiston Respublikasi Qurolli Kuchlari qanday maqsadlarda tuziladi? "
        "1) Qurolli Kuchlar davlat suverenitetini va hududiy yaxlitligini, aholining tinch hayoti va xavfsizligini himoya qilish uchun tuziladi (152-modda). "
        "2) Davlat o'z xavfsizligini ta'minlash uchun yetarli darajada Qurolli Kuchlariga ega (153-modda).\n\nHuquqiy asos: 152-, 153-moddalar.</javob>"
    )
    res_q2 = v.verify(
        q2_with_answer,
        "O‘zbekiston Respublikasi Qurolli Kuchlari qanday maqsadlarda tuziladi? Davlat o‘z xavfsizligini ta’minlash uchun qanday konstitutsiyaviy majburiyatlarga ega?",
        _mock_retrieval(152, 153),
    )
    assert res_q2.needs_repair is False


def test_v3_micro_orchestrator_decomposition_and_routing():
    from app.agent.orchestrator import decompose_for_micro_orchestrator, should_orchestrate

    case_q = (
        "Sudda fuqarolik ishi ko‘rib chiqilayotgan vaqtda mahalliy davlat organi rahbari sudyaga o‘zi manfaatdor bo‘lgan tomon foydasiga qaror chiqarish haqida ko‘rsatma berdi. "
        "Sud qonunda nazarda tutilgan asoslar mavjud bo‘lmasa-da, sud majlisini yopiq shaklda o‘tkazdi. "
        "Sud yuritilayotgan tilni bilmaydigan tarafga tarjimon xizmatidan foydalanish va o‘z ona tilida so‘zlash imkoniyati berilmadi. "
        "Ushbu uchta holatga sudyalarning mustaqilligi, sud muhokamasining oshkoraligi va sud ishlarini yuritish tiliga oid konstitutsiyaviy kafolatlar asosida alohida huquqiy baho bering."
    )
    tasks = decompose_for_micro_orchestrator(case_q)
    assert len(tasks) == 3
    assert "ko‘rsatma berdi" in tasks[0] and "sudyalarning mustaqilligi" in tasks[0]
    assert "yopiq shaklda" in tasks[1]
    assert "tarjimon" in tasks[2]

    r_case = _mock_retrieval(136, 137, 139)
    r_case.question_type = "situational_logical"
    assert should_orchestrate(case_q, r_case) is True

    short_q = "Konstitutsiyaning 27-moddasi nima haqida?"
    r_short = _mock_retrieval(27)
    assert should_orchestrate(short_q, r_short) is False


def test_verifier_polarity_and_scope_validator():
    v = ConstitutionalVerifier(ROOT, _mock_cache())
    bad_imm = "<javob>Deputatning daxlsizligi har qanday huquqiy javobgarlikdan butunlay ozod etilishini anglatadi. 104-modda.</javob>"
    res1 = v.verify(bad_imm, "Deputat daxlsizligi nimani anglatadi?", _mock_retrieval(104))
    assert res1.needs_repair is True
    assert "ANGLATMAYDI" in res1.repair_reason

    bad_cap = "<javob>Poytaxtni ko'chirish oddiy qonun bilan o'zgartirilishi mumkin. 6-modda, 154-modda.</javob>"
    res2 = v.verify(bad_cap, "Poytaxtni ko'chirish tartibi qanday?", _mock_retrieval(6, 154))
    assert res2.needs_repair is True
    assert "BO'LMAYDI" in res2.repair_reason
