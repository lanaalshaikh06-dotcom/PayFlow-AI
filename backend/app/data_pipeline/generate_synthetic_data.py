from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from app.data_pipeline.seed_customers import DEFAULT_REFERENCE_TIME
from app.data_pipeline.seed_merchants import load_mock_merchants

# Deterministic PRNG (mulberry32) matching frontend/src/utils/random.ts
SEED = 20261122


class Mulberry32:
    def __init__(self, seed: int = SEED) -> None:
        self.a = seed & 0xFFFFFFFF

    def __call__(self) -> float:
        self.a = (self.a + 0x6D2B79F5) & 0xFFFFFFFF
        t = ((self.a ^ (self.a >> 15)) * (1 | self.a)) & 0xFFFFFFFF
        t = (t + ((t ^ (t >> 7)) * (61 | t))) ^ t
        t = t & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0


def _between(rnd: Mulberry32, lo: float, hi: float) -> float:
    return lo + rnd() * (hi - lo)


def _pick(rnd: Mulberry32, arr: list[Any]) -> Any:
    return arr[int(rnd() * len(arr))]


def _weighted(rnd: Mulberry32, items: list[tuple[Any, float]]) -> Any:
    total = sum(w for _, w in items)
    r = rnd() * total
    for val, w in items:
        r -= w
        if r <= 0:
            return val
    return items[-1][0]


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _add_minutes(base_dt: datetime, minutes: float) -> datetime:
    return base_dt + timedelta(seconds=round(minutes * 60))


NAMES: list[tuple[str, str, str, str]] = [
    ("Yusuf", "Khalil", "يوسف", "خليل"),
    ("Hana", "Barakat", "هناء", "بركات"),
    ("Samir", "Dabbas", "سمير", "دباس"),
    ("Rim", "Nasrallah", "ريم", "نصر الله"),
    ("Fadi", "Mansour", "فادي", "منصور"),
    ("Dina", "Shaheen", "دينا", "شاهين"),
    ("Karim", "Abboud", "كريم", "عبود"),
    ("Salma", "Idris", "سلمى", "إدريس"),
    ("Tamer", "Jaber", "تامر", "جابر"),
    ("Leen", "Azzam", "لين", "عزام"),
    ("Bilal", "Kassem", "بلال", "قاسم"),
    ("Aya", "Zureik", "آية", "زريق"),
    ("Hadi", "Sleiman", "هادي", "سليمان"),
    ("Mona", "Rashid", "منى", "راشد"),
    ("Zaid", "Qasem", "زيد", "قاسم"),
    ("Reem", "Tawil", "ريم", "طويل"),
    ("Ali", "Hijazi", "علي", "حجازي"),
    ("Jana", "Fakhoury", "جنى", "فخوري"),
    ("Walid", "Saad", "وليد", "سعد"),
    ("Noor", "Abdallah", "نور", "عبد الله"),
    ("Emma", "Clarke", "إيما", "كلارك"),
    ("Lucas", "Bennett", "لوكاس", "بينيت"),
    ("Sophie", "Turner", "صوفي", "تيرنر"),
    ("Ryan", "Walker", "رايان", "ووكر"),
]

CITIES: list[dict[str, str]] = [
    {"en": "Amman", "ar": "عمّان"},
    {"en": "Cairo", "ar": "القاهرة"},
    {"en": "Dubai", "ar": "دبي"},
    {"en": "Riyadh", "ar": "الرياض"},
    {"en": "Beirut", "ar": "بيروت"},
]

PRIORITY_BY_CATEGORY: dict[str, str] = {
    "UNAUTHORIZED_TRANSACTION": "P1_CRITICAL",
    "ACCOUNT_ACCESS": "P1_CRITICAL",
    "DELAYED_TRANSFER": "P2_HIGH",
    "DUPLICATE_CHARGE": "P2_HIGH",
    "MISSING_REFUND": "P2_HIGH",
    "INCORRECT_RECIPIENT": "P2_HIGH",
    "FAILED_PAYMENT": "P3_NORMAL",
    "UNEXPECTED_SUBSCRIPTION_CHARGE": "P3_NORMAL",
    "UNEXPECTED_FEE": "P3_NORMAL",
    "OTHER": "P3_NORMAL",
}

TEMPLATES: dict[str, list[dict[str, str]]] = {
    "DELAYED_TRANSFER": [
        {"en": "I sent ${amt} to a friend and the money was deducted from my wallet, but it hasn't arrived.", "ar": "حوّلت {amt} دولارًا إلى صديق وتم خصم المبلغ من محفظتي لكنه لم يصل."},
        {"en": "My transfer {tx} is still processing after more than an hour. The recipient has not received the money.", "ar": "ما زال التحويل {tx} قيد المعالجة بعد أكثر من ساعة والمستلم لم يستلم المبلغ."},
        {"en": "The transfer of ${amt} hasn't arrived yet and its status has not changed.", "ar": "لم يصل التحويل البالغ {amt} دولارًا بعد ولم تتغير حالته."},
    ],
    "DUPLICATE_CHARGE": [
        {"en": "I was charged twice by {m} for the same payment of ${amt}.", "ar": "تم خصم مبلغ {amt} دولارًا مرتين من {m} للدفعة نفسها."},
        {"en": "There are two identical charges from {m} on my account ({tx} is a duplicate).", "ar": "هناك خصمان متطابقان من {m} في حسابي ({tx} مكرر)."},
        {"en": "{m} deducted ${amt} double for one renewal.", "ar": "خصم {m} مبلغ {amt} دولارًا بشكل مضاعف لتجديد واحد."},
    ],
    "UNAUTHORIZED_TRANSACTION": [
        {"en": "I didn't make the payment of ${amt} to {m}. I don't recognize this transaction.", "ar": "لم أقم بالدفع بقيمة {amt} دولارًا إلى {m}. لا أعرف هذه المعاملة."},
        {"en": "An unauthorized payment ({tx}) was taken from my wallet.", "ar": "تم سحب دفعة غير مصرح بها ({tx}) من محفظتي."},
        {"en": "This charge from {m} is not me. Please check my account.", "ar": "هذا الخصم من {m} لم أقم به. أرجو فحص حسابي."},
    ],
    "FAILED_PAYMENT": [
        {"en": "My payment to {m} failed and I want to confirm I wasn't charged ${amt}.", "ar": "فشلت دفعتي إلى {m} وأريد التأكد من أنه لم يتم خصم {amt} دولارًا."},
        {"en": "The payment {tx} was declined and the app shows an error.", "ar": "تم رفض الدفعة {tx} ويظهر التطبيق رسالة خطأ."},
        {"en": "My payment to {m} keeps failing.", "ar": "تفشل دفعتي إلى {m} باستمرار."},
    ],
    "MISSING_REFUND": [
        {"en": "My refund of ${amt} from {m} was approved but the money never showed up in my wallet.", "ar": "تمت الموافقة على استرداد {amt} دولارًا من {m} لكن المبلغ لم يظهر في محفظتي."},
        {"en": "I'm still waiting for my refund ({tx}) from {m}. It has been over two weeks.", "ar": "ما زلت أنتظر الاسترداد ({tx}) من {m}. مرّ أكثر من أسبوعين."},
        {"en": "Where is my money back for the returned order from {m}? Refund of ${amt}.", "ar": "أين استرجاع أموالي عن الطلب المُرجَع من {m}؟ استرداد بقيمة {amt} دولارًا."},
    ],
    "INCORRECT_RECIPIENT": [
        {"en": "I sent ${amt} to the wrong person by mistake. Please help me recover it.", "ar": "أرسلت {amt} دولارًا إلى الشخص الخطأ بالخطأ. أرجو مساعدتي في استرجاعه."},
        {"en": "I entered the wrong recipient wallet for transfer {tx}.", "ar": "أدخلت محفظة مستلم خاطئ للتحويل {tx}."},
        {"en": "My transfer went to the wrong recipient. I typed one digit incorrectly.", "ar": "ذهب تحويلي إلى مستلم خاطئ. أخطأت في كتابة رقم واحد."},
    ],
    "UNEXPECTED_SUBSCRIPTION_CHARGE": [
        {"en": "{m} charged ${amt} for a subscription I cancelled.", "ar": "خصمت {m} مبلغ {amt} دولارًا لاشتراك قمت بإلغائه."},
        {"en": "My subscription renewal with {m} was charged after I had cancelled it ({tx}).", "ar": "تم خصم تجديد اشتراكي لدى {m} بعد أن ألغيته ({tx})."},
        {"en": "The {m} subscription renews every month and I was charged ${amt} again.", "ar": "يتجدد اشتراك {m} كل شهر وتم خصم {amt} دولارًا مرة أخرى."},
    ],
    "ACCOUNT_ACCESS": [
        {"en": "I can't log in to my account and the reset code never arrives.", "ar": "لا أستطيع تسجيل الدخول إلى حسابي ولا يصلني رمز إعادة التعيين."},
        {"en": "My account is locked after several login attempts.", "ar": "حسابي مقفل بعد عدة محاولات لتسجيل الدخول."},
        {"en": "I lost access to my account after changing my phone.", "ar": "فقدت الوصول إلى حسابي بعد تغيير هاتفي."},
    ],
    "UNEXPECTED_FEE": [
        {"en": "I was charged an extra fee on my transfer {tx} that I didn't expect.", "ar": "تم خصم رسوم إضافية على تحويلي {tx} لم أكن أتوقعها."},
        {"en": "Why is there a fee on a ${amt} transfer?", "ar": "لماذا توجد رسوم على تحويل بقيمة {amt} دولارًا؟"},
        {"en": "The fee shown on my last transfer looks wrong.", "ar": "تبدو الرسوم المعروضة على آخر تحويل لي غير صحيحة."},
    ],
    "OTHER": [
        {"en": "I'd like to understand how to raise my wallet limits.", "ar": "أرغب في معرفة كيفية رفع حدود محفظتي."},
        {"en": "The app is slow when I open my transaction history.", "ar": "التطبيق بطيء عند فتح سجل معاملاتي."},
        {"en": "Can you explain how the complaint process works?", "ar": "هل يمكنكم شرح كيفية سير عملية الشكاوى؟"},
    ],
}

BASE_WEIGHTS: list[tuple[str, float]] = [
    ("DELAYED_TRANSFER", 10),
    ("DUPLICATE_CHARGE", 12),
    ("UNAUTHORIZED_TRANSACTION", 3),
    ("FAILED_PAYMENT", 10),
    ("MISSING_REFUND", 9),
    ("INCORRECT_RECIPIENT", 4),
    ("UNEXPECTED_SUBSCRIPTION_CHARGE", 9),
    ("ACCOUNT_ACCESS", 5),
    ("UNEXPECTED_FEE", 6),
    ("OTHER", 5),
]

SUBSCRIPTION_MERCHANTS = {"M-01", "M-02", "M-03"}


def _default_sequence(tx_type: str, status: str) -> list[tuple[str, float, str]]:
    if tx_type == "WALLET_TRANSFER":
        if status == "COMPLETED":
            return [("CREATED", 0, "INTERNAL"), ("FEE_DISPLAYED", 0.05, "INTERNAL"), ("DEBITED", 0.1, "INTERNAL"), ("PROCESSING", 0.2, "SYSTEM"), ("CREDITED", 0.4, "INTERNAL"), ("COMPLETED", 0.5, "INTERNAL")]
        if status == "PROCESSING":
            return [("CREATED", 0, "INTERNAL"), ("FEE_DISPLAYED", 0.05, "INTERNAL"), ("DEBITED", 0.1, "INTERNAL"), ("PROCESSING", 0.2, "SYSTEM")]
        if status == "PENDING":
            return [("CREATED", 0, "INTERNAL"), ("FEE_DISPLAYED", 0.05, "INTERNAL"), ("PENDING", 0.1, "INTERNAL")]
        if status == "CANCELLED":
            return [("CREATED", 0, "INTERNAL"), ("FEE_DISPLAYED", 0.05, "INTERNAL"), ("PENDING", 0.1, "INTERNAL"), ("CANCELLED", 1, "INTERNAL")]
        if status == "FAILED":
            return [("CREATED", 0, "INTERNAL"), ("FEE_DISPLAYED", 0.05, "INTERNAL"), ("FAILED", 0.2, "SYSTEM")]
        return [("CREATED", 0, "INTERNAL")]
    if tx_type == "WALLET_TOPUP":
        if status == "COMPLETED":
            return [("CREATED", 0, "INTERNAL"), ("PENDING", 0.2, "INTERNAL"), ("PROCESSING", 0.5, "SYSTEM"), ("PROVIDER_CONFIRMED", 1, "PROVIDER"), ("CREDITED", 1.2, "INTERNAL"), ("COMPLETED", 1.3, "INTERNAL")]
        if status == "FAILED":
            return [("CREATED", 0, "INTERNAL"), ("PENDING", 0.2, "INTERNAL"), ("PROVIDER_FAILED", 1, "PROVIDER"), ("FAILED", 1.1, "SYSTEM")]
        if status == "PROCESSING":
            return [("CREATED", 0, "INTERNAL"), ("PENDING", 0.2, "INTERNAL"), ("PROCESSING", 0.5, "SYSTEM")]
        return [("CREATED", 0, "INTERNAL"), ("PENDING", 0.2, "INTERNAL")]
    if tx_type in ("MERCHANT_PAYMENT", "SUBSCRIPTION_PAYMENT"):
        if status == "COMPLETED":
            return [("CREATED", 0, "INTERNAL"), ("DEBITED", 0.1, "INTERNAL"), ("SENT_TO_PROVIDER", 0.2, "SYSTEM"), ("PROVIDER_CONFIRMED", 0.5, "PROVIDER"), ("COMPLETED", 0.6, "INTERNAL")]
        if status == "FAILED":
            return [("CREATED", 0, "INTERNAL"), ("SENT_TO_PROVIDER", 0.2, "SYSTEM"), ("PROVIDER_FAILED", 0.4, "PROVIDER"), ("FAILED", 0.5, "SYSTEM")]
        if status == "PROCESSING":
            return [("CREATED", 0, "INTERNAL"), ("DEBITED", 0.1, "INTERNAL"), ("SENT_TO_PROVIDER", 0.2, "SYSTEM"), ("PROCESSING", 0.3, "SYSTEM")]
        if status == "PENDING":
            return [("CREATED", 0, "INTERNAL"), ("PENDING", 0.1, "INTERNAL")]
        return [("CREATED", 0, "INTERNAL")]
    # REFUND
    if status == "COMPLETED":
        return [("REFUND_REQUESTED", 0, "INTERNAL"), ("REFUND_APPROVED", 1440, "INTERNAL"), ("REFUND_PROCESSING", 1500, "SYSTEM"), ("REFUND_COMPLETED", 8640, "PROVIDER"), ("CREDITED", 8641, "INTERNAL"), ("COMPLETED", 8642, "INTERNAL")]
    return [("REFUND_REQUESTED", 0, "INTERNAL"), ("REFUND_APPROVED", 1440, "INTERNAL"), ("REFUND_PROCESSING", 1500, "SYSTEM")]


def _ref_for(tx_id: str) -> tuple[str, str]:
    digits = "".join(ch for ch in tx_id if ch.isdigit())
    n = int(digits, 10) if digits else 0
    return (
        f"PFR-{str(480000 + n * 37)[:6]}",
        f"PRV-{100000 + ((n * 7919) % 900000):06d}",
    )


def _build_tx(
    tx_id: str,
    customer: dict[str, Any],
    tx_type: str,
    amount: Decimal,
    status: str,
    created_dt: datetime,
    merchant: dict[str, str] | None = None,
    counterparty: dict[str, Any] | None = None,
    direction: str | None = None,
    fee: Decimal | None = None,
    provider_status: str | None = None,
    refund_status: str | None = None,
    related_transaction_id: str | None = None,
    sequence: list[tuple[str, float, str]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    dir_val = direction or ("IN" if tx_type in ("WALLET_TOPUP", "REFUND") else "OUT")
    if fee is None:
        fee = (
            Decimal("0.50")
            if (tx_type == "WALLET_TRANSFER" and status not in ("FAILED", "CANCELLED") and dir_val == "OUT")
            else Decimal("0.00")
        )

    seq = sequence if sequence is not None else _default_sequence(tx_type, status)
    events_raw: list[tuple[datetime, str, str]] = []
    for code, mins, src in seq:
        events_raw.append((_add_minutes(created_dt, mins), code, src))
    events_raw.sort(key=lambda x: x[0])

    events = [
        {
            "id": f"{tx_id}-E{idx + 1}",
            "transaction_id": tx_id,
            "event_time": _iso(ev_dt),
            "code": code,
            "source": src,
        }
        for idx, (ev_dt, code, src) in enumerate(events_raw)
    ]

    me_party = {
        "name_en": customer["name_en"],
        "name_ar": customer["name_ar"],
        "identifier": customer["wallet_id"],
    }
    other_party = (
        {"name_en": merchant["name"], "name_ar": merchant["name"], "identifier": merchant["id"]}
        if merchant is not None
        else counterparty
    )

    if tx_type == "WALLET_TOPUP":
        sender = {"name_en": "Card top-up (simulated)", "name_ar": "شحن بالبطاقة (محاكاة)", "identifier": "PRV-CARD"}
        recipient = me_party
    elif tx_type == "REFUND":
        sender = other_party
        recipient = me_party
    elif dir_val == "IN":
        sender = other_party
        recipient = me_party
    else:
        sender = me_party
        recipient = other_party

    ref, prv_ref = _ref_for(tx_id)
    has_provider = tx_type != "WALLET_TRANSFER"
    prv_status = provider_status or (
        ("CONFIRMED" if status == "COMPLETED" else "FAILED" if status == "FAILED" else "UNCONFIRMED")
        if has_provider
        else None
    )

    tx_dict: dict[str, Any] = {
        "id": tx_id,
        "customer_id": customer["id"],
        "transaction_type": tx_type,
        "direction": dir_val,
        "amount": amount.quantize(Decimal("0.01")),
        "fee": fee.quantize(Decimal("0.01")),
        "currency": "USD",
        "status": status,
        "created_at": _iso(created_dt),
        "updated_at": events[-1]["event_time"] if events else _iso(created_dt),
        "merchant_id": merchant["id"] if merchant is not None else None,
        "reference": ref,
        "provider_reference": prv_ref if has_provider else None,
        "provider_status": prv_status,
        "refund_status": refund_status,
        "related_transaction_id": related_transaction_id,
        "sender_name_en": sender["name_en"] if sender else None,
        "sender_name_ar": sender["name_ar"] if sender else None,
        "sender_identifier": sender["identifier"] if sender else None,
        "recipient_name_en": recipient["name_en"] if recipient else None,
        "recipient_name_ar": recipient["name_ar"] if recipient else None,
        "recipient_identifier": recipient["identifier"] if recipient else None,
    }
    return tx_dict, events


def generate_mvp_dataset(
    reference_time: datetime = DEFAULT_REFERENCE_TIME,
    showcase_customers: list[dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Generate deterministic MVP dataset matching frontend/src/mock/generator.ts + showcase scenarios."""
    rnd = Mulberry32(SEED)
    merchants = load_mock_merchants()
    m_by_id = {m["id"]: m for m in merchants}
    sub_merchants = [m for m in merchants if m["id"] in SUBSCRIPTION_MERCHANTS]
    non_sub_merchants = [m for m in merchants if m["id"] not in SUBSCRIPTION_MERCHANTS]

    # 1. Generate 24 synthetic customers (CUS-2001 .. CUS-2024)
    gen_customers: list[dict[str, Any]] = []
    for i, (fe, le, fa, la) in enumerate(NAMES):
        city = CITIES[i % len(CITIES)]
        bal = round(_between(rnd, 40, 1800), 2)
        joined_days = round(_between(rnd, 90, 700))
        gen_customers.append(
            {
                "id": f"CUS-{2001 + i}",
                "name_en": f"{fe} {le}",
                "name_ar": f"{fa} {la}",
                "email": f"{fe}.{le}@example.com".lower(),
                "phone": f"+000 555 02{i + 1:02d}",
                "wallet_id": f"WAL-{200100 + i}",
                "balance": Decimal(f"{bal:.2f}"),
                "kyc_verified": True,
                "joined_at": (reference_time - timedelta(days=joined_days)).isoformat().replace("+00:00", "Z"),
                "city_en": city["en"],
                "city_ar": city["ar"],
                "preferred_language": "en" if i % 3 == 0 else "ar",
            }
        )

    def pick_merchant(cat: str) -> dict[str, str]:
        r = rnd()
        if cat == "DUPLICATE_CHARGE":
            return m_by_id["M-01"] if r < 0.65 else _pick(rnd, merchants)
        if cat == "UNEXPECTED_SUBSCRIPTION_CHARGE":
            return m_by_id["M-02"] if r < 0.6 else _pick(rnd, [m_by_id["M-01"], m_by_id["M-03"]])
        if cat == "MISSING_REFUND":
            return m_by_id["M-04"] if r < 0.65 else _pick(rnd, merchants)
        return _pick(rnd, merchants)

    def amount_for(m: dict[str, str] | None = None) -> Decimal:
        if m is None:
            return Decimal(str(_pick(rnd, [20, 35, 50, 75, 100, 150, 200, 250]))).quantize(Decimal("0.01"))
        mid = m["id"]
        if mid == "M-01":
            return Decimal("12.99")
        if mid == "M-02":
            return Decimal("29.00")
        if mid == "M-03":
            return Decimal("49.00")
        if mid == "M-04":
            return Decimal(str(round(_between(rnd, 20, 120)))).quantize(Decimal("0.01"))
        if mid == "M-05":
            return Decimal(f"{_between(rnd, 10, 40):.2f}")
        if mid == "M-06":
            return Decimal(f"{_between(rnd, 4, 20):.2f}")
        return Decimal(str(round(_between(rnd, 5, 60)))).quantize(Decimal("0.01"))

    # 2. Complaint plans (90 complaints with embedded synthetic scenarios)
    plans: list[dict[str, Any]] = []
    for _ in range(8):
        plans.append({"category": "DELAYED_TRANSFER", "days_ago": _between(rnd, 0.6, 13)})
    for _ in range(4):
        plans.append({"category": "DUPLICATE_CHARGE", "days_ago": _between(rnd, 1.5, 24), "merchant_id": "M-01"})
    for _ in range(3):
        plans.append({"category": "UNEXPECTED_SUBSCRIPTION_CHARGE", "days_ago": _between(rnd, 2, 25), "merchant_id": "M-02"})
    for _ in range(3):
        plans.append({"category": "MISSING_REFUND", "days_ago": _between(rnd, 2, 25), "merchant_id": "M-04"})
    for _ in range(2):
        plans.append({"category": "UNAUTHORIZED_TRANSACTION", "days_ago": _between(rnd, 3, 40)})
    while len(plans) < 90:
        plans.append({"category": _weighted(rnd, BASE_WEIGHTS), "days_ago": _between(rnd, 0.3, 83)})

    tx_counter = 0
    raw_txs: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    temp_complaints: list[dict[str, Any]] = []

    def next_temp_tx() -> str:
        nonlocal tx_counter
        tx_counter += 1
        return f"TMP-{tx_counter}"

    for plan in plans:
        customer = _pick(rnd, gen_customers)
        created_dt = reference_time - timedelta(days=plan["days_ago"])
        age_days = plan["days_ago"]
        cat = plan["category"]

        if PRIORITY_BY_CATEGORY[cat] == "P1_CRITICAL":
            dur_hours = _between(rnd, 12, 48)
        elif cat == "MISSING_REFUND":
            dur_hours = _between(rnd, 120, 216)
        else:
            dur_hours = _between(rnd, 24, 120)

        can_resolve = age_days * 24 > dur_hours + 1
        wants_resolved = can_resolve and rnd() < (0.88 if age_days > 14 else 0.35)
        closed = False
        if wants_resolved:
            closed = age_days * 24 > dur_hours + 72 and rnd() < 0.35
            status = "CLOSED" if closed else "RESOLVED"
        else:
            if age_days < 3 and rnd() < 0.3:
                status = "NEW"
            else:
                status = _weighted(rnd, [("ASSIGNED", 3), ("UNDER_INVESTIGATION", 5), ("AWAITING_INFORMATION", 2)])

        resolved = status in ("RESOLVED", "CLOSED")
        temp_tx: str | None = None
        merchant: dict[str, str] | None = None
        amount = Decimal("0.00")

        if cat in ("DELAYED_TRANSFER", "INCORRECT_RECIPIENT", "UNEXPECTED_FEE"):
            amount = amount_for()
            tx_dt = created_dt - timedelta(minutes=_between(rnd, 35, 140))
            stuck = cat == "DELAYED_TRANSFER" and not resolved
            other = _pick(rnd, [c for c in gen_customers if c["id"] != customer["id"]])
            temp_tx = next_temp_tx()
            raw_txs.append(
                _build_tx(
                    temp_tx,
                    customer,
                    "WALLET_TRANSFER",
                    amount,
                    "PROCESSING" if stuck else "COMPLETED",
                    tx_dt,
                    counterparty={"name_en": other["name_en"], "name_ar": other["name_ar"], "identifier": other["wallet_id"]},
                )
            )
        elif cat == "DUPLICATE_CHARGE":
            merchant = m_by_id[plan["merchant_id"]] if "merchant_id" in plan else pick_merchant(cat)
            amount = amount_for(merchant)
            tx_dt = created_dt - timedelta(hours=_between(rnd, 3, 40))
            tx_type = "SUBSCRIPTION_PAYMENT" if merchant["id"] in SUBSCRIPTION_MERCHANTS else "MERCHANT_PAYMENT"
            raw_txs.append(_build_tx(next_temp_tx(), customer, tx_type, amount, "COMPLETED", tx_dt, merchant=merchant))
            temp_tx = next_temp_tx()
            raw_txs.append(_build_tx(temp_tx, customer, tx_type, amount, "COMPLETED", tx_dt + timedelta(minutes=1), merchant=merchant))
        elif cat in ("UNAUTHORIZED_TRANSACTION", "FAILED_PAYMENT"):
            merchant = pick_merchant(cat)
            amount = (
                Decimal(str(round(_between(rnd, 40, 300)))).quantize(Decimal("0.01"))
                if cat == "UNAUTHORIZED_TRANSACTION"
                else amount_for(merchant)
            )
            tx_type = "SUBSCRIPTION_PAYMENT" if merchant["id"] in SUBSCRIPTION_MERCHANTS else "MERCHANT_PAYMENT"
            temp_tx = next_temp_tx()
            raw_txs.append(
                _build_tx(
                    temp_tx,
                    customer,
                    tx_type,
                    amount,
                    "FAILED" if cat == "FAILED_PAYMENT" else "COMPLETED",
                    created_dt - timedelta(hours=_between(rnd, 2, 30)),
                    merchant=merchant,
                )
            )
        elif cat == "UNEXPECTED_SUBSCRIPTION_CHARGE":
            merchant = m_by_id[plan["merchant_id"]] if "merchant_id" in plan else pick_merchant(cat)
            amount = amount_for(merchant)
            temp_tx = next_temp_tx()
            raw_txs.append(
                _build_tx(
                    temp_tx,
                    customer,
                    "SUBSCRIPTION_PAYMENT",
                    amount,
                    "COMPLETED",
                    created_dt - timedelta(hours=_between(rnd, 5, 60)),
                    merchant=merchant,
                )
            )
        elif cat == "MISSING_REFUND":
            merchant = m_by_id[plan["merchant_id"]] if "merchant_id" in plan else pick_merchant(cat)
            amount = amount_for(merchant)
            r_dt = created_dt - timedelta(days=18)
            orig_tx = next_temp_tx()
            raw_txs.append(
                _build_tx(
                    orig_tx,
                    customer,
                    "MERCHANT_PAYMENT",
                    amount,
                    "COMPLETED",
                    r_dt - timedelta(days=5),
                    merchant=merchant,
                )
            )
            temp_tx = next_temp_tx()
            seq = (
                [("REFUND_REQUESTED", 0, "INTERNAL"), ("REFUND_APPROVED", 2 * 1440, "INTERNAL"), ("REFUND_PROCESSING", 2 * 1440 + 30, "SYSTEM"), ("REFUND_COMPLETED", 19 * 1440, "PROVIDER"), ("CREDITED", 19 * 1440 + 1, "INTERNAL"), ("COMPLETED", 19 * 1440 + 2, "INTERNAL")]
                if resolved
                else [("REFUND_REQUESTED", 0, "INTERNAL"), ("REFUND_APPROVED", 2 * 1440, "INTERNAL"), ("REFUND_PROCESSING", 2 * 1440 + 30, "SYSTEM")]
            )
            raw_txs.append(
                _build_tx(
                    temp_tx,
                    customer,
                    "REFUND",
                    amount,
                    "COMPLETED" if resolved else "PROCESSING",
                    r_dt,
                    merchant=merchant,
                    refund_status="COMPLETED" if resolved else "PROCESSING",
                    related_transaction_id=orig_tx,
                    sequence=seq,
                )
            )

        assignee: str | None = None
        escalated_to: str | None = None
        if status != "NEW":
            if cat in ("UNAUTHORIZED_TRANSACTION", "ACCOUNT_ACCESS"):
                assignee = "EMP-05"
                escalated_to = "SECURITY"
            elif cat in ("DELAYED_TRANSFER", "DUPLICATE_CHARGE", "MISSING_REFUND", "INCORRECT_RECIPIENT"):
                if rnd() < 0.55:
                    assignee = _pick(rnd, ["EMP-03", "EMP-04"])
                    escalated_to = "DISPUTES" if cat == "INCORRECT_RECIPIENT" else "PAYMENT_OPERATIONS"
                else:
                    assignee = _pick(rnd, ["EMP-01", "EMP-02", "EMP-06"])
            else:
                assignee = _pick(rnd, ["EMP-01", "EMP-02", "EMP-06"])

        temp_complaints.append(
            {
                "category": cat,
                "customer": customer,
                "created_dt": created_dt,
                "temp_tx": temp_tx,
                "status": status,
                "lang": "ar" if rnd() < 0.55 else "en",
                "template_index": int(rnd() * 3),
                "amount": amount,
                "merchant": merchant,
                "resolved_after_min": round(dur_hours * 60) if resolved else None,
                "closed": closed,
                "assignee": assignee,
                "escalated_to": escalated_to,
            }
        )

    # 3. Ordinary transactions to reach ~200 total
    ordinary_count = max(0, 200 - len(raw_txs))
    for _ in range(ordinary_count):
        customer = _pick(rnd, gen_customers)
        tx_type = _weighted(
            rnd,
            [
                ("WALLET_TOPUP", 25),
                ("WALLET_TRANSFER", 30),
                ("MERCHANT_PAYMENT", 30),
                ("SUBSCRIPTION_PAYMENT", 15),
            ],
        )
        merchant = (
            _pick(rnd, non_sub_merchants)
            if tx_type == "MERCHANT_PAYMENT"
            else _pick(rnd, sub_merchants)
            if tx_type == "SUBSCRIPTION_PAYMENT"
            else None
        )
        status = _weighted(rnd, [("COMPLETED", 92), ("FAILED", 5), ("CANCELLED", 3)])
        if status == "CANCELLED" and tx_type != "WALLET_TRANSFER":
            status = "COMPLETED"
        amount = (
            Decimal(str(_pick(rnd, [50, 100, 150, 200, 250, 300, 500]))).quantize(Decimal("0.01"))
            if tx_type == "WALLET_TOPUP"
            else amount_for(merchant)
        )
        other = (
            _pick(rnd, [c for c in gen_customers if c["id"] != customer["id"]])
            if tx_type == "WALLET_TRANSFER"
            else None
        )
        raw_txs.append(
            _build_tx(
                next_temp_tx(),
                customer,
                tx_type,
                amount,
                status,
                reference_time - timedelta(days=_between(rnd, 0.1, 84)),
                merchant=merchant,
                counterparty=(
                    {"name_en": other["name_en"], "name_ar": other["name_ar"], "identifier": other["wallet_id"]}
                    if other
                    else None
                ),
            )
        )

    # 4. Sort transactions chronologically and assign final TX-0601+ IDs
    raw_txs.sort(key=lambda pair: pair[0]["created_at"])
    id_map: dict[str, str] = {}
    for idx, (tx_dict, _) in enumerate(raw_txs):
        id_map[tx_dict["id"]] = f"TX-{601 + idx:04d}"

    final_txs: list[dict[str, Any]] = []
    final_events: list[dict[str, Any]] = []
    for tx_dict, ev_list in raw_txs:
        nid = id_map[tx_dict["id"]]
        ref, prv_ref = _ref_for(nid)
        tx_copy = dict(tx_dict)
        tx_copy["id"] = nid
        tx_copy["reference"] = ref
        if tx_copy["provider_reference"] is not None:
            tx_copy["provider_reference"] = prv_ref
        if tx_copy["related_transaction_id"] is not None:
            tx_copy["related_transaction_id"] = id_map[tx_copy["related_transaction_id"]]
        final_txs.append(tx_copy)

        for idx, ev in enumerate(ev_list):
            ev_copy = dict(ev)
            ev_copy["id"] = f"{nid}-E{idx + 1}"
            ev_copy["transaction_id"] = nid
            final_events.append(ev_copy)

    # 5. Build 90 complaints + complaint activities
    temp_complaints.sort(key=lambda c: c["created_dt"])
    final_complaints: list[dict[str, Any]] = []
    final_activities: list[dict[str, Any]] = []

    for idx, tc in enumerate(temp_complaints):
        comp_id = f"C-{601 + idx:04d}"
        cat = tc["category"]
        tx_id = id_map[tc["temp_tx"]] if tc["temp_tx"] else None
        tpl = TEMPLATES[cat][tc["template_index"]]
        amt_str = f"{tc['amount']:.2f}"
        m_name = tc["merchant"]["name"] if tc["merchant"] else "the merchant"
        tx_label = tx_id or "the transaction"

        def fill(s: str) -> str:
            return s.replace("{amt}", amt_str).replace("{m}", m_name).replace("{tx}", tx_label)

        lang = tc["lang"]
        description = fill(tpl["ar"] if lang == "ar" else tpl["en"])
        translation = fill(tpl["en"] if lang == "ar" else tpl["ar"])
        created_dt = tc["created_dt"]

        steps: list[dict[str, Any]] = [
            {
                "activity_type": "CREATED",
                "at_min": 0,
                "actor_kind": "CUSTOMER",
                "actor_id": tc["customer"]["id"],
                "visibility": "CUSTOMER",
            }
        ]
        rv = tc["assignee"] or "EMP-06"
        review_status = "PENDING"
        if tc["status"] != "NEW":
            review_status = "PENDING" if (tc["status"] == "ASSIGNED" and rnd() < 0.5) else "ACCEPTED"
            if review_status == "ACCEPTED":
                steps.append(
                    {
                        "activity_type": "AI_REVIEWED",
                        "at_min": 8,
                        "actor_kind": "EMPLOYEE",
                        "actor_id": rv,
                        "visibility": "INTERNAL",
                        "category": cat,
                        "priority": PRIORITY_BY_CATEGORY[cat],
                    }
                )
            steps.append(
                {
                    "activity_type": "ASSIGNED",
                    "at_min": 20,
                    "actor_kind": "EMPLOYEE",
                    "actor_id": "EMP-06",
                    "visibility": "CUSTOMER",
                    "assignee_id": tc["assignee"],
                    "from_status": "NEW",
                    "to_status": "ASSIGNED",
                }
            )
            if tc["status"] != "ASSIGNED":
                steps.append(
                    {
                        "activity_type": "STATUS_CHANGED",
                        "at_min": 45,
                        "actor_kind": "EMPLOYEE",
                        "actor_id": tc["assignee"],
                        "visibility": "CUSTOMER",
                        "from_status": "ASSIGNED",
                        "to_status": "UNDER_INVESTIGATION",
                    }
                )
            if tc["escalated_to"]:
                steps.append(
                    {
                        "activity_type": "ESCALATED",
                        "at_min": 70,
                        "actor_kind": "EMPLOYEE",
                        "actor_id": tc["assignee"],
                        "visibility": "INTERNAL",
                        "team": tc["escalated_to"],
                    }
                )
            if tc["status"] == "AWAITING_INFORMATION":
                steps.append(
                    {
                        "activity_type": "INFO_REQUESTED",
                        "at_min": 120,
                        "actor_kind": "EMPLOYEE",
                        "actor_id": tc["assignee"],
                        "visibility": "CUSTOMER",
                        "message": "يرجى تزويدنا بمزيد من التفاصيل حول المشكلة." if lang == "ar" else "Please share more details about the issue.",
                        "from_status": "UNDER_INVESTIGATION",
                        "to_status": "AWAITING_INFORMATION",
                    }
                )
            if tc["resolved_after_min"] is not None:
                steps.append(
                    {
                        "activity_type": "RESOLVED",
                        "at_min": tc["resolved_after_min"],
                        "actor_kind": "EMPLOYEE",
                        "actor_id": tc["assignee"],
                        "visibility": "CUSTOMER",
                        "message": "Investigation completed and the customer was informed (synthetic record).",
                        "from_status": "UNDER_INVESTIGATION",
                        "to_status": "RESOLVED",
                    }
                )
                if tc["closed"]:
                    steps.append(
                        {
                            "activity_type": "STATUS_CHANGED",
                            "at_min": tc["resolved_after_min"] + 3 * 1440,
                            "actor_kind": "EMPLOYEE",
                            "actor_id": tc["assignee"],
                            "visibility": "CUSTOMER",
                            "from_status": "RESOLVED",
                            "to_status": "CLOSED",
                        }
                    )

        comp_activities: list[dict[str, Any]] = []
        resolved_at: str | None = None
        resolution: str | None = None
        reviewed_at: str | None = None

        for a_idx, st in enumerate(steps):
            occ_str = _iso(_add_minutes(created_dt, st["at_min"]))
            if st["activity_type"] == "RESOLVED":
                resolved_at = occ_str
                resolution = st.get("message")
            if st["activity_type"] == "AI_REVIEWED" and review_status != "PENDING":
                reviewed_at = occ_str
            comp_activities.append(
                {
                    "id": f"{comp_id}-A{a_idx + 1}",
                    "complaint_id": comp_id,
                    "occurred_at": occ_str,
                    "activity_type": st["activity_type"],
                    "actor_kind": st["actor_kind"],
                    "actor_id": st.get("actor_id"),
                    "visibility": st["visibility"],
                    "message": st.get("message"),
                    "from_status": st.get("from_status"),
                    "to_status": st.get("to_status"),
                    "assignee_id": st.get("assignee_id"),
                    "team": st.get("team"),
                    "category": st.get("category"),
                    "priority": st.get("priority"),
                }
            )

        final_activities.extend(comp_activities)
        final_complaints.append(
            {
                "id": comp_id,
                "customer_id": tc["customer"]["id"],
                "category": cat,
                "description": description,
                "original_language": lang,
                "description_translation": translation,
                "related_transaction_id": tx_id,
                "status": tc["status"],
                "priority": PRIORITY_BY_CATEGORY[cat],
                "assignee_id": tc["assignee"],
                "escalated_to": tc["escalated_to"],
                "channel": "PORTAL",
                "created_at": _iso(created_dt),
                "updated_at": comp_activities[-1]["occurred_at"],
                "resolved_at": resolved_at,
                "resolution": resolution,
                "ai_review_status": review_status,
                "reviewed_by": rv if review_status == "ACCEPTED" else None,
                "reviewed_at": reviewed_at,
                "final_category": cat if review_status == "ACCEPTED" else None,
                "final_priority": PRIORITY_BY_CATEGORY[cat] if review_status == "ACCEPTED" else None,
            }
        )

    return {
        "customers": gen_customers,
        "transactions": final_txs,
        "transaction_events": final_events,
        "complaints": final_complaints,
        "complaint_activities": final_activities,
    }
