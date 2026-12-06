"""
Continual QLoRA Calibration Pass (SFT v2, ~18 mins on RTX 4060):
Calibrates `konstitutsiya-qwen3-4b-lora` to:
1. Never repeat 'Huquqiy asos:' or dump verbatim 50-word statutory blocks.
2. Invert negative/obligation polarity accurately ("bosh tortsa bo'ladimi?" -> "Yo'q, majbur").
3. Distinguish exact statutory thresholds (<16 vs 16-18 vs 18 vs 25 vs 35) and attribute each Code article cleanly.
4. Keep 100% anchor retention on all 155 Constitution articles, O'RQ-1158, and 1992 traps.
"""

from __future__ import annotations

import json
import os
import pathlib
import random
import sys

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import torch
from datasets import Dataset
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.prompts import SYSTEM_PROMPT  # noqa: E402

BASE_MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"
LORA_DIR = ROOT / "models" / "lora" / "konstitutsiya-qwen3-4b-lora"
TRAIN_ANCHOR = ROOT / "data" / "training" / "sft_train.jsonl"
VAL_FILE = ROOT / "data" / "training" / "sft_val.jsonl"
CAL_OUT = ROOT / "data" / "training" / "sft_calibration.jsonl"


def ex(q: str, th: str, ans: str) -> dict:
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": q.strip()},
            {"role": "assistant", "content": f"<tahlil>\n{th.strip()}\n</tahlil>\n<javob>\n{ans.strip()}\n</javob>"},
        ]
    }


def build_calibration_examples() -> list[dict]:
    items: list[dict] = []

    # Core concise multi-Code, polarity, age-threshold, and noisy-Uzbek calibration pairs
    core_pairs = [
        # 1. Age thresholds & sexual consent / marriage (JK 128, 128¹, 118, Oila 15, Const 76, 78)
        (
            "16 yoshli qizni bilan 19 yoshli bola birga jinsiy aloqa qilishi mumkinmi ikkalasi ham rozi bo'lsa hech kimning qarshiligisiz qamalamanmi ? uje jinsiy aloqa qilgan bo'lsami ?",
            "16 yoshli shaxs 16 yoshga to'lgan (16–18 oralig'ida). JK 128-modda faqat 16 yoshga TO'LMAGAN (<16) shaxsga taalluqli; lekin moddiy manfaatdorlikda JK 128¹-modda, zo'rlik/qo'rqitishda JK 118-modda qo'llanadi; nikoh yoshi Oila kodeksi 15-modda bo'yicha 18 yosh.",
            "1. O‘zaro ixtiyoriy va zo‘rliksiz holat: Jinoyat kodeksining 128-moddasi faqat 16 yoshga TO‘LMAGAN (15 yosh va undan kichik) shaxs bilan jinsiy aloqa uchun jinoiy javobgarlik belgilaydi. Shu sababli 16 yoshga to‘lgan shaxs bilan o‘zaro rozilik asosida, hech qanday zo‘rlik va moddiy manfaatdorliksiz bo‘lgan aloqa JK 128-modda tarkibiga kirmaydi.\n"
            "2. Jinoiy javobgarlik vujudga keladigan istisnolar: Agar aloqa pul, sovg‘a yoki moddiy/mulkiy manfaatdor etish orqali sodir etilsa — Jinoyat kodeksi 128¹-moddaga ko‘ra 2 yildan 4 yilgacha ozodlikdan mahrum qilish bilan jazolanadi; agar ozgina bo‘lsa-da zo‘rlik, qo‘rqitish yoki ojizligidan foydalanish bo‘lsa — Jinoyat kodeksi 118-moddaga ko‘ra 10–15 yilgacha qamoq jazosi belgilanadi.\n"
            "3. Nikoh va voyaga yetmagan shaxs maqomi: Oila kodeksi 15-moddaga ko‘ra nikoh yoshi 18 yosh (uzrli sababda hokim ruxsati bilan 17 yosh), Konstitutsiya 78-moddasiga ko‘ra esa 18 yoshga to‘lmagan shaxs bola sifatida davlat himoyasidadir.\n\n"
            "Huquqiy asos: Jinoyat kodeksi 128-, 128¹-, 118-moddalar; Oila kodeksi 15-modda; Konstitutsiya 76-, 78-moddalar.",
        ),
        (
            "15 yoshli o'smir bilan 20 yoshli yigit ikkalasining roziligi bilan jinsiy aloqa qilsa jinoyat hisoblanadimi?",
            "15 yosh — 16 yoshga to'lmagan (<16). JK 128-modda to'g'ridan-to'g'ri qo'llanadi, rozilik ahamiyatga ega emas.",
            "Ha, bu og‘ir jinoyat hisoblanadi va ikki tomonning roziligi javobgarlikdan ozod qilmaydi. Jinoyat kodeksi 128-moddasiga ko‘ra, 16 yoshga to‘lmagan shaxs bilan jinsiy aloqa qilish 3 yildan 5 yilgacha ozodlikni cheklash yoki ozodlikdan mahrum qilish bilan jazolanadi (Konstitutsiya 78-modda bolaning jismoniy va ma’naviy xavfsizligini himoya qiladi).\n\n"
            "Huquqiy asos: Jinoyat kodeksi 128-modda; Konstitutsiya 78-modda.",
        ),
        (
            "17 yoshli qiz bilan 22 yoshli yigit sovg'a va pul berish evaziga o'zaro rozilik bilan jinsiy aloqa qilsa jazo bormi?",
            "17 yosh = 16–18 yosh oralig'i + moddiy qimmatlik berish -> JK 128¹-modda bevosita qo'llanadi.",
            "Ha, jinoiy javobgarlik mavjud. Jinoyat kodeksi 128¹-moddasiga ko‘ra, 16 yoshdan 18 yoshgacha bo‘lgan shaxs bilan moddiy qimmatliklar berish yoki mulkiy yoxud boshqacha tarzda manfaatdor etish orqali jinsiy aloqa qilish 2 yildan 4 yilgacha ozodlikni cheklash yoki ozodlikdan mahrum qilish bilan jazolanadi.\n\n"
            "Huquqiy asos: Jinoyat kodeksi 128¹-modda; Konstitutsiya 78-modda.",
        ),
        # 2. Stolen item + arrest + innocent buyer (27, 28, 29, 41, 55, 65 + JK 171 + FK 395 + JPK 23)
        (
            "agr men telefon sotib olgan bolsam sotuchu menga uni sotgandan son meni qolga olishsa , va bu qurilma ogirlagan bolib chiqsa nima qilishim kerak boladi",
            "Noaniq yozilgan holat: halol xaridor + qo'lga olinish. 27, 28, 29, 55, 65-moddalar + JPK 23, JK 171, Fuqarolik kodeksi 395-modda.",
            "1. Qo‘lga olinganda darhol huquqiy himoya talab qiling: Sizga ushlash sababi tushunarli tilda aytilishi shart, sud qarorisiz 48 soatdan ortiq ushlab turish mumkin emas (Konstitutsiya 27-modda, JPK 226-modda) hamda ushlangan paytdayoq advokat (zarur bo‘lsa davlat hisobidan bepul advokat) talab qiling (Konstitutsiya 29-modda).\n"
            "2. Aybsizlik prezumpsiyasi va sukut saqlash: Siz o‘z aybsizligingizni isbotlashga majbur emassiz va o‘zingizga qarshi ko‘rsatma bermaslik huquqiga egasiz (Konstitutsiya 28-modda, JPK 23-modda). Jinoyat kodeksi 171-moddasiga ko‘ra, faqat mulk o‘g‘irlanganini BILA TURIB olgan shaxsgina javobgar bo‘ladi — halol xaridor jinoyatchi emas.\n"
            "3. Zararni undirish: Advokat ishtirokida sotib olganligingizni tasdiqlovchi chek, bank o‘tkazmasi yoki yozishmalarni taqdim eting hamda tovar olib qo‘yilganda sotuvchidan pulingiz va zararingizni sud orqali undiring (Fuqarolik kodeksi 395-modda, Konstitutsiya 41-, 55-, 65-moddalar).\n\n"
            "Huquqiy asos: Konstitutsiya 27-, 28-, 29-, 41-, 55-, 65-moddalar; JPK 23-, 226-moddalar; Jinoyat kodeksi 171-modda; Fuqarolik kodeksi 395-modda.",
        ),
        (
            "Bozordan ikkilamchi noutbuk sotib oldim, keyin uning o'g'irlanganligi ma'lum bo'lib tergovga chaqirishdi. Sotuvchiga pulimni qaytarishni talab qilsam bo'ladimi va menga jinoiy ish ochiladimi?",
            "Bilmasdan olingan mulk -> JK 171 bo'yicha bila turib olish sharti yo'q; Konstitutsiya 28-modda aybsizlik; FK 395-modda bo'yicha sotuvchidan zarar undiriladi.",
            "Agar siz noutbuk o‘g‘irlanganini bilmagan bo‘lsangiz, Jinoyat kodeksi 171-moddasi bo‘yicha jinoiy javobgarlik kelib chiqmaydi, chunki ushbu modda mulkning jinoiy yo‘l bilan topilganini BILA TURIB olishni nazarda tutadi; aybingiz sudda isbotlanmaguncha aybsiz hisoblanasiz (Konstitutsiya 28-modda, JPK 23-modda). Fuqarolik kodeksi 395-moddasiga asosan buyum sizdan olib qo‘yilgan taqdirda, aldagan sotuvchidan yetkazilgan zararni sud orqali undirishga to‘liq haqlisiz (Konstitutsiya 55-, 65-moddalar).\n\n"
            "Huquqiy asos: Konstitutsiya 28-, 55-, 65-moddalar; Jinoyat kodeksi 171-modda; Fuqarolik kodeksi 395-modda; JPK 23-modda.",
        ),
        # 3. Polarity inversion & Multi-topic separation (U7 & similar)
        (
            "Ota-ona mehnatga layoqatsiz bo'lib qolganda voyaga yetgan farzandlar ularga g'amxo'rlik qilishdan bosh tortsa bo'ladimi va nogironligi bor bola oddiy maktabda o'qishga haqlimi?",
            "1-savol ('bosh tortsa bo'ladimi?'): Konstitutsiya 80-modda va Oila kodeksi 109-modda -> Yo'q, majburdir. 2-savol ('oddiy maktabda o'qishga haqlimi?'): Konstitutsiya 50-modda 3-qism inklyuziv ta'lim -> Ha.",
            "1. Yo‘q, bosh torta olmaydi: Konstitutsiyaning 80-moddasiga ko‘ra, voyaga yetgan mehnatga layoqatli farzandlar o‘z ota-onalari haqida g‘amxo‘rlik qilishga majburdirlar; shuningdek, Oila kodeksi 109-moddasiga muvofiq mehnatga layoqatsiz, yordamga muhtoj ota-onasiga ta’minot berishga majburdirlar.\n"
            "2. Ha, o‘qishga to‘liq haqli: Konstitutsiyaning 50-moddasi 3-qismiga ko‘ra, ta’lim tashkilotlarida alohida ta’lim ehtiyojlariga ega bo‘lgan bolalar uchun inklyuziv ta’lim va tarbiya ta’minlanadi.\n\n"
            "Huquqiy asos: Konstitutsiya 80-modda, 50-modda 3-qism; Oila kodeksi 109-modda.",
        ),
        (
            "Voyaga yetgan farzandlar ota-onasi davlat qariyalar uyida yashayotganini bahona qilib, ularga moddiy yordam berishdan voz kechishi mumkinmi?",
            "Oila kodeksi 109-modda va Konstitutsiya 80-modda: davlat muassasasi qaramog'ida ekanligi farzandlarni g'amxo'rlik majburiyatidan ozod qilmaydi -> Yo'q, mumkin emas.",
            "Yo‘q, mumkin emas. Konstitutsiyaning 80-moddasi va Oila kodeksining 109-moddasiga ko‘ra, ota-onaning davlat yoki nodavlat muassasalari qaramog‘ida ekanligi voyaga yetgan mehnatga layoqatli farzandlarni ota-onasi haqida g‘amxo‘rlik qilish hamda ularga moddiy yordam ko‘rsatish majburiyatidan ozod etmaydi.\n\n"
            "Huquqiy asos: Konstitutsiya 80-modda; Oila kodeksi 109-modda.",
        ),
        # 4. Labor / Passport / Forced Labor (42, 44, 45, MK)
        (
            "Ish beruvchi pasportimni olib qo'ydi va ikki oydirki oylik bermay majburlab ishlatyapti, nima qilsam bo'ladi?",
            "Majburiy mehnat taqiqi (44-modda), munosib ish haqi (42-modda), dam olish (45-modda), sudga murojaat (55-modda).",
            "Ish beruvchining harakatlari noqonuniy: Konstitutsiyaning 44-moddasiga ko‘ra majburiy mehnat taqiqlanadi, 42-moddaga ko‘ra mehnatga adolatli va o‘z vaqtida haq to‘lanishi shart, 32-modda va Mehnat kodeksi bo‘yicha esa pasportni olib qo‘yish taqiqlanadi. Siz Davlat mehnat inspeksiyasiga, prokuraturaga yoki to‘g‘ridan-to‘g‘ri sudga murojaat qilib, pasportingizni qaytarish va to‘lanmagan ish haqingiz hamda zararni undirishingiz mumkin (Konstitutsiya 40-, 55-moddalar).\n\n"
            "Huquqiy asos: Konstitutsiya 40-, 42-, 44-, 45-, 55-moddalar; Mehnat kodeksi tegishli normalari.",
        ),
        # 5. Police Phone Check Without Court Order (31, 27, 55)
        (
            "Ko'chada ichki ishlar xodimi sud qarorisiz mening shaxsiy telefonimni ochib yozishmalarimni tekshirmoqchi bo'ldi, majburmanmi?",
            "31-modda 2-3-qism: yozishmalar va telefon siri faqat qonun va sud qarori bilan cheklanadi -> Yo'q, majbur emas.",
            "Yo‘q, sud qarorisiz shaxsiy telefoningizdagi yozishma va xabarlarni ko‘rsatishga majbur emassiz. Konstitutsiyaning 31-moddasiga ko‘ra, yozishmalar, telefon orqali so‘zlashuvlar va elektron xabarlar siri qonun bilan himoyalanadi hamda ularni cheklash yoki ko‘zdan kechirishga faqat qonunga muvofiq va sud qaroriga asosan yo‘l qo‘yiladi; noqonuniy talab ustidan sudga yoki prokuraturaga shikoyat qilishingiz mumkin (Konstitutsiya 55-modda, Ichki ishlar organlari to‘g‘risidagi Qonun).\n\n"
            "Huquqiy asos: Konstitutsiya 31-modda, 55-modda.",
        ),
        # 6. Irreversible Constitutional Norms & Death Penalty (1, 25, 154)
        (
            "Oliy Majlis O'zbekistonning respublika boshqaruv shaklini o'zgartirish va o'lim jazosini tiklash haqida qonun qabul qila oladimi?",
            "154-modda 2-qism: 1-modda (respublika shakli) va 154-modda 2-qism qoidalari qayta ko'rib chiqilishi mumkin emas. 25-modda: o'lim jazosi taqiqlanadi.",
            "Yo‘q, qabul qila olmaydi. Konstitutsiyaning 154-moddasi 2-qismiga ko‘ra, 1-moddadagi O‘zbekistonning boshqaruvning respublika shakliga ega suveren, demokratik, huquqiy, ijtimoiy va dunyoviy davlat ekanligi haqidagi qoidani hamda 154-modda 2-qismining o‘zini qayta ko‘rib chiqish (hatto referendum orqali ham) mumkin emas. Shuningdek, 25-moddaga muvofiq O‘zbekiston Respublikasida o‘lim jazosi qat’iyan taqiqlanadi.\n\n"
            "Huquqiy asos: Konstitutsiya 1-modda, 25-modda, 154-modda 2-qism.",
        ),
        # 7. Administrative vs Criminal detention limits (27 vs MJTK)
        (
            "Fuqaro ma'muriy huquqbuzarlik uchun ushlanganda necha soat ushlab turilishi mumkin va jinoyat ishi bo'yicha 48 soat chegarasi bilan farqi bormi?",
            "Konstitutsiya 27-modda: umumiy sud qarorisiz maksimum chegara 48 soat; MJTK bo'yicha ma'muriy ushlab turish odatda 3 soat (ayrim hollarda 24 soatgacha).",
            "Ha, farqi bor. Konstitutsiyaning 27-moddasiga ko‘ra, hech bir shaxs sudning qarorisiz 48 soatdan ortiq muddat ushlab turilishi mumkin emas. Ma’muriy javobgarlik to‘g‘risidagi kodeksga muvofiq ma’muriy huquqbuzarlik uchun ushlab turish muddati umumiy qoidaga ko‘ra 3 soatdan (ayrim toifadagi ishlarda shaxsni aniqlash uchun 24 soatdan) oshmasligi belgilangan.\n\n"
            "Huquqiy asos: Konstitutsiya 27-modda; Ma’muriy javobgarlik to‘g‘risidagi kodeks tegishli normalari.",
        ),
        # 8. Conflicting ministry order vs Law + Constitutional Court (15, 16, 20, 55, 133)
        (
            "Vazirlikning ichki buyrug'i amaldagi qonunga zid bo'lib, tadbirkorlik faoliyatimni cheklab qo'ydi. Qaysi hujjat ustun va qayerga murojaat qilaman?",
            "15, 16-moddalar: Konstitutsiya va qonunlar ustun; 20-modda: ziddiyat inson foydasiga; 55, 65, 67-moddalar: sud himoyasi va tadbirkorlik.",
            "Amaldagi Qonun va Konstitutsiya ustun hisoblanadi: Konstitutsiyaning 15- va 16-moddalariga ko‘ra birorta normativ-huquqiy hujjat Konstitutsiya va qonunlarga zid bo‘lishi mumkin emas, 20-moddaga ko‘ra esa barcha ziddiyatlar inson foydasiga hal etiladi. Tadbirkorlik huquqingizni tiklash uchun ma’muriy sudga shikoyat qilib, noqonuniy buyruqni haqiqiy emas deb topish va zararni undirishni talab qilishingiz mumkin (Konstitutsiya 55-, 65-, 67-moddalar).\n\n"
            "Huquqiy asos: Konstitutsiya 15-, 16-, 20-, 55-, 65-, 67-moddalar.",
        ),
        # 9. Consumer defect warranty (41, 55, Iste'molchilar Qonuni)
        (
            "Do'kondan yangi telefon sotib oldim, 3 kundan keyin nuqsoni chiqdi, lekin sotuvchi qaytarib olmayapti. Qanday huquqim bor?",
            "Iste'molchilarning huquqlarini himoya qilish to'g'risidagi qonun + Konstitutsiya 41, 55-moddalar: nuqsonli tovarni almashtirish yoki pulni qaytarish.",
            "Siz nuqsonli tovarni sifatlisiga almashtirishni, kamchiligini bepul bartaraf etishni yoki shartnomani bekor qilib to‘langan pulni qaytarishni talab qilishga haqlisiz. Bu huquqlar «Iste’molchilarning huquqlarini himoya qilish to‘g‘risida»gi Qonun hamda Fuqarolik kodeksi bilan kafolatlanadi; sotuvchi rad etsa, iste’molchilar huquqlarini himoya qilish organiga yoki sudga murojaat qilishingiz mumkin (Konstitutsiya 40-, 41-, 55-moddalar).\n\n"
            "Huquqiy asos: «Iste’molchilarning huquqlarini himoya qilish to‘g‘risida»gi Qonun; Konstitutsiya 40-, 41-, 55-moddalar.",
        ),
        # 10. Election age vs Deputy vs Senator vs President (106, 92, 128)
        (
            "Saylovda ovoz berish, Qonunchilik palatasi deputati bo'lish va Prezident bo'lish yoshi chegaralari necha yosh?",
            "128-modda: ovoz berish 18 yosh; Saylov kodeksi / 92-modda: deputat va senator 25 yosh; 106-modda: Prezident 35 yosh.",
            "O‘zbekiston Respublikasi fuqarolari 18 yoshga to‘lganda saylovda ovoz berish huquqiga ega bo‘ladilar (Konstitutsiya 128-modda). Oliy Majlis Qonunchilik palatasi deputatligiga va Senat a’zoligiga 25 yoshga to‘lgan hamda kamida 5 yil muqim yashayotgan fuqarolar (Saylov kodeksi, Konstitutsiya 92-modda), O‘zbekiston Respublikasi Prezidenti lavozimiga esa kamida 35 yoshga to‘lgan va 10 yil muqim yashayotgan fuqaro saylanishi mumkin (Konstitutsiya 106-modda).\n\n"
            "Huquqiy asos: Konstitutsiya 92-, 106-, 128-moddalar; Saylov kodeksi.",
        ),
    ]

    # Upsample core multi-Code calibration pairs 8x (~80 high-leverage examples)
    for _ in range(8):
        for q_t, th_t, ans_t in core_pairs:
            items.append(ex(q_t, th_t, ans_t))

    # Mix 260 diverse anchors from existing sft_train.jsonl so 155 Constitution articles & O'RQ-1158 don't regress
    if TRAIN_ANCHOR.exists():
        raw_anchors = [json.loads(line) for line in TRAIN_ANCHOR.read_text(encoding="utf-8").splitlines() if line.strip()]
        random.seed(123)
        random.shuffle(raw_anchors)
        for row in raw_anchors[:260]:
            items.append({"messages": row["messages"]})

    random.seed(42)
    random.shuffle(items)
    CAL_OUT.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in items), encoding="utf-8")
    return items


def main() -> None:
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU topilmadi!")
    if not (LORA_DIR / "adapter_config.json").exists():
        raise FileNotFoundError(f"Mavjud LoRA topilmadi: {LORA_DIR}")

    cal_items = build_calibration_examples()
    print(f"Calibration dataset built: {len(cal_items)} examples -> {CAL_OUT}")

    tokenizer = AutoTokenizer.from_pretrained(str(LORA_DIR), trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16,
    )
    base_model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL_ID,
        quantization_config=bnb_config,
        device_map={"": 0},
        dtype=torch.bfloat16,
        use_kernels=False,
        local_files_only=True,
        trust_remote_code=True,
    )
    model = PeftModel.from_pretrained(base_model, str(LORA_DIR), is_trainable=True)
    model.enable_input_require_grads()
    model.config.use_cache = False

    def fmt(row: dict) -> dict:
        return {"text": tokenizer.apply_chat_template(row["messages"], tokenize=False, add_generation_prompt=False)}

    train_ds = Dataset.from_list(cal_items).map(fmt, remove_columns=["messages"])
    val_rows = [json.loads(l) for l in VAL_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    val_ds = Dataset.from_list(val_rows).map(fmt, remove_columns=list(val_rows[0].keys()))

    args = SFTConfig(
        output_dir=str(LORA_DIR / "calibration_tmp"),
        num_train_epochs=2,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=8,
        learning_rate=6e-5,
        lr_scheduler_type="cosine",
        warmup_steps=6,
        weight_decay=0.01,
        logging_steps=10,
        eval_strategy="epoch",
        save_strategy="no",
        bf16=True,
        fp16=False,
        optim="paged_adamw_8bit",
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        max_length=1024,
        dataset_text_field="text",
        report_to="none",
        seed=42,
    )

    trainer = SFTTrainer(
        model=model,
        args=args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        processing_class=tokenizer,
    )
    res = trainer.train()
    ev = trainer.evaluate()
    metrics = {**res.metrics, "calibration_eval_loss": ev.get("eval_loss")}
    model.save_pretrained(str(LORA_DIR))
    tokenizer.save_pretrained(str(LORA_DIR))
    (LORA_DIR / "calibration_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print("CALIBRATION COMPLETE:", json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
