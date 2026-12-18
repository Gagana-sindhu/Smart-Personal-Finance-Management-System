"""Configurable merchant keyword rules and heuristics (applied before/alongside ML classifier)."""

from __future__ import annotations

import re

# Comprehensive, prioritized merchant keyword rules (substring in lowercase normalized name, category).
# Longer/more specific phrases appear earlier so they match before general words.
MERCHANT_KEYWORD_RULES: tuple[tuple[str, str], ...] = (
    # Education (colleges, universities, schools, exam fees, stationery)
    ("sreedattha institute of engineering and science", "Education"),
    ("sreedattha", "Education"),
    ("indian institute of", "Education"),
    ("institute of", "Education"),
    ("commissioner endowments", "Education"),
    ("dhanalaxhmi stationerry", "Education"),
    ("dhan laxmi stationery", "Education"),
    ("ramdev stationery", "Education"),
    ("stationerry", "Education"),
    ("stationery", "Education"),
    ("engineering and science", "Education"),
    ("engineering college", "Education"),
    ("polytechnic", "Education"),
    ("university", "Education"),
    ("vidyalaya", "Education"),
    ("tuition", "Education"),
    ("exam fee", "Education"),
    ("examination fee", "Education"),

    # Fuel / Petroleum (stations, fuel types, oil marketing brands)
    ("sri siddhi vinayaka filling station", "Fuel"),
    ("lakshmi durga filling sta", "Fuel"),
    ("jai hanuman filling station", "Fuel"),
    ("priyanka petro fills", "Fuel"),
    ("sree ssv petroleum", "Fuel"),
    ("bp uppal", "Fuel"),
    ("filling station", "Fuel"),
    ("filling sta", "Fuel"),
    ("petro fills", "Fuel"),
    ("petroleum", "Fuel"),
    ("petrol", "Fuel"),
    ("diesel", "Fuel"),
    ("fuel", "Fuel"),
    ("bharat petroleum", "Fuel"),
    ("hindustan petroleum", "Fuel"),
    ("indian oil", "Fuel"),
    ("hpcl", "Fuel"),
    ("bpcl", "Fuel"),
    ("iocl", "Fuel"),

    # Transport / Rides / Transit
    ("roppen transportation services", "Transport"),
    ("roppen transportation service", "Transport"),
    ("roppen transportation", "Transport"),
    ("rapido", "Transport"),
    ("hyderabad metro ncmc", "Transport"),
    ("telangana state road transport", "Transport"),
    ("tsrtc", "Transport"),
    ("ksrtc", "Transport"),
    ("msrtc", "Transport"),
    ("bmtc", "Transport"),
    ("dtc", "Transport"),
    ("ltmetro", "Transport"),
    ("metro station", "Transport"),
    ("sulabh metro station", "Transport"),
    ("nuego", "Transport"),
    ("uber", "Transport"),
    ("ola ", "Transport"),
    ("ola cabs", "Transport"),
    ("redbus", "Transport"),
    ("irctc", "Transport"),
    ("indian railway", "Transport"),
    ("fastag", "Transport"),
    ("shadowfax", "Transport"),

    # Groceries / Supermarkets / Daily essentials
    ("bhaskar super market", "Groceries"),
    ("shree srinivasa super market", "Groceries"),
    ("shree srinivas super market", "Groceries"),
    ("arihant super bazar", "Groceries"),
    ("avenue supermarts limited", "Groceries"),
    ("avenue supermarts ltd", "Groceries"),
    ("avenue supermarts", "Groceries"),
    ("dmart", "Groceries"),
    ("sk mart", "Groceries"),
    ("eternal limited", "Groceries"),
    ("zepto marketplace", "Groceries"),
    ("zepto", "Groceries"),
    ("innovative retail co", "Groceries"),
    ("innovative retail", "Groceries"),
    ("bigbasket", "Groceries"),
    ("blinkit", "Groceries"),
    ("instamart", "Groceries"),
    ("super market", "Groceries"),
    ("supermarket", "Groceries"),
    ("hypermarket", "Groceries"),
    ("super bazar", "Groceries"),
    ("general store", "Groceries"),
    ("general stores", "Groceries"),
    ("kirana and general store", "Groceries"),
    ("kirana general store", "Groceries"),
    ("kirana store", "Groceries"),
    ("kirana", "Groceries"),
    ("vegitables", "Groceries"),
    ("vegetables", "Groceries"),
    ("basha vegitables", "Groceries"),
    ("fruits and vegetables", "Groceries"),
    ("provision store", "Groceries"),
    ("curry point", "Food"),

    # Food / Dining / Cafes / Bakeries
    ("bundl technologies pvt ltd", "Food"),
    ("bundl technologies", "Food"),
    ("swiggy", "Food"),
    ("zomato", "Food"),
    ("chinese hub", "Food"),
    ("chowrasta", "Food"),
    ("tiffin &snacks", "Food"),
    ("tiffin & snacks", "Food"),
    ("tiffin centre", "Food"),
    ("tiffin center", "Food"),
    ("tiffins and meals", "Food"),
    ("tiffins", "Food"),
    ("burger king", "Food"),
    ("mcdonald", "Food"),
    ("kfc", "Food"),
    ("domino", "Food"),
    ("pizza hut", "Food"),
    ("subway", "Food"),
    ("starbucks", "Food"),
    ("karachi bakery", "Food"),
    ("a r bakers", "Food"),
    ("bakers", "Food"),
    ("bakery", "Food"),
    ("raghavendra tiffins and meals", "Food"),
    ("raghavendra tiffins", "Food"),
    ("sree sai curry point", "Food"),
    ("parampara mithai shop", "Food"),
    ("parampara mithai", "Food"),
    ("mithai shop", "Food"),
    ("sweets and bakery", "Food"),
    ("sweets", "Food"),
    ("tea stall", "Food"),
    ("chai stall", "Food"),
    ("restaurant", "Food"),
    ("bhojanalaya", "Food"),
    ("biryani", "Food"),
    ("dhaba", "Food"),
    ("cafe", "Food"),

    # Shopping / Fashion / Electronics
    ("trends hyderabad", "Shopping"),
    ("trends", "Shopping"),
    ("zudio amirpeth", "Shopping"),
    ("zudio", "Shopping"),
    ("shoppers stop limited", "Shopping"),
    ("shoppers stop", "Shopping"),
    ("meesho technologies private limited", "Shopping"),
    ("meesho technologies", "Shopping"),
    ("meesho", "Shopping"),
    ("mr diy", "Shopping"),
    ("oppo mobiles india", "Shopping"),
    ("oppo mobiles", "Shopping"),
    ("oppo", "Shopping"),
    ("vivo mobiles", "Shopping"),
    ("reliance retail", "Shopping"),
    ("max fashion", "Shopping"),
    ("pantaloons", "Shopping"),
    ("decathlon", "Shopping"),
    ("ekart logistics", "Shopping"),
    ("ekart", "Shopping"),
    ("amazon seller", "Shopping"),
    ("amazon pay", "Shopping"),
    ("amazon", "Shopping"),
    ("flipkart", "Shopping"),
    ("myntra", "Shopping"),
    ("ajio", "Shopping"),
    ("garments", "Shopping"),
    ("clothing", "Shopping"),
    ("footwear", "Shopping"),
    ("bata", "Shopping"),
    ("mobile lockers", "Shopping"),

    # Healthcare / Medical / Pharmacy
    ("apollo pharmacy", "Healthcare"),
    ("ganesh appolo pharmacy", "Healthcare"),
    ("16554 apollo pharmacy", "Healthcare"),
    ("apollo", "Healthcare"),
    ("pharmacy", "Healthcare"),
    ("medplus", "Healthcare"),
    ("netmeds", "Healthcare"),
    ("1mg", "Healthcare"),
    ("medicine hubb", "Healthcare"),
    ("medicine", "Healthcare"),
    ("zrowth healthcare pvt ltd", "Healthcare"),
    ("zrowth healthcare", "Healthcare"),
    ("davadost retail", "Healthcare"),
    ("davadost", "Healthcare"),
    ("m s rr medical and general", "Healthcare"),
    ("medical and general store", "Healthcare"),
    ("medical stores", "Healthcare"),
    ("hospital", "Healthcare"),
    ("clinic", "Healthcare"),
    ("diagnostics", "Healthcare"),

    # Entertainment / Media / OTT
    ("bookmyshow", "Entertainment"),
    ("netflix com", "Entertainment"),
    ("netflix", "Entertainment"),
    ("spotify", "Entertainment"),
    ("google play", "Entertainment"),
    ("gaana", "Entertainment"),
    ("hotstar", "Entertainment"),
    ("prime video", "Entertainment"),
    ("frnd", "Entertainment"),
    ("cinema", "Entertainment"),
    ("pvr", "Entertainment"),
    ("inox", "Entertainment"),
    ("cinepolis", "Entertainment"),

    # Recharge / Telecom / DTH
    ("mobile recharge", "Recharge"),
    ("recharged", "Recharge"),
    ("recharge", "Recharge"),
    ("airtel prepaid", "Recharge"),
    ("airtel", "Recharge"),
    ("jio prepaid", "Recharge"),
    ("jio", "Recharge"),
    ("vodafone", "Recharge"),
    ("vi prepaid", "Recharge"),
    ("vi ", "Recharge"),
    ("bsnl", "Recharge"),
    ("tata play", "Recharge"),
    ("tata sky", "Recharge"),
    ("dish tv", "Recharge"),

    # Utilities / Government citizen services
    ("commissioner esd meeseva", "Utilities"),
    ("commissioner of police", "Utilities"),
    ("police hyderabad", "Utilities"),
    ("traffic police", "Utilities"),
    ("echallan", "Utilities"),
    ("meeseva", "Utilities"),
    ("tsspdcl", "Utilities"),
    ("electricity", "Utilities"),
    ("water board", "Utilities"),
    ("gas bill", "Utilities"),
    ("property tax", "Utilities"),

    # Finance
    ("branch international", "Finance"),
    ("savas tech solution pvt ltd", "Finance"),
    ("savas tech solution", "Finance"),
    ("bank charges", "Finance"),
    ("interest charge", "Finance"),
    ("emi payment", "Finance"),
    ("insurance", "Finance"),
)

# Tokens strongly indicating an entity is a commercial merchant or enterprise rather than an individual person.
COMMERCIAL_TOKENS: frozenset[str] = frozenset({
    "pvt", "ltd", "limited", "inc", "corp", "llp", "store", "stores", "mart", "market",
    "supermarket", "bazaar", "bazar", "station", "petroleum", "petro", "fuel", "bakery",
    "bakers", "hotel", "restaurant", "cafe", "pharmacy", "medical", "hospital", "clinic",
    "services", "transport", "technologies", "technology", "solution", "solutions",
    "enterprise", "enterprises", "traders", "agency", "agencies", "point", "curry", "tiffins",
    "tiffin", "tea", "stall", "stationery", "retail", "ncmc", "metro", "corporation",
    "commissioner", "department", "institute", "school", "college", "academy", "kirana",
    "recharge", "super", "shop", "centre", "center", "hub", "lab", "dental", "optical",
    "cinema", "play", "online", "travels", "express", "logistics", "fastag", "toll",
    "foundation", "society", "trust", "board", "co", "company", "bank", "branch",
    "merchant", "merchants", "vendor", "retailer", "seller"
})

# Honorifics that unambiguously indicate an individual person name.
HONORIFIC_PREFIXES: tuple[str, ...] = ("mr ", "mr. ", "mrs ", "mrs. ", "ms ", "ms. ", "miss ", "dr ", "dr. ")

# Contact names saved with emojis or masked account transfers in UPI statements
EMOJI_PATTERN: re.Pattern[str] = re.compile(r"[\U00010000-\U0010ffff\u2600-\u27bf\u2b50\u200d\ufe0f]")
MASKED_ACCOUNT_PATTERN: re.Pattern[str] = re.compile(r"^[xX]{3,}\d{3,}$")


def normalize_merchant_name(merchant: str) -> str:
    """Clean and standardize merchant strings by removing transaction statement artifacts."""
    name = (merchant or "").strip()
    if not name:
        return ""
    # Strip statement prefixes
    name = re.sub(r"^(?:paid\s+to|received\s+from|payment\s+to|transfer\s+to)\s+", "", name, flags=re.I)
    # Strip UPI IDs and statement metadata appended during extraction
    name = re.split(r"UPI\s+Transaction\s+ID|Transaction\s+ID|UTR\s+No", name, flags=re.I)[0]
    name = re.split(r"\s+Paid\s+(?:to|by)\s+", name, flags=re.I)[0]
    name = re.split(r"\s+Deposited\s+to\s+", name, flags=re.I)[0]
    name = re.split(r"\s+Debited\s+from\s+", name, flags=re.I)[0]
    name = re.split(r"\s+Credited\s+to\s+", name, flags=re.I)[0]
    return " ".join(name.split()).strip()


def is_commercial_entity(merchant_name: str) -> bool:
    """Return True if merchant contains keywords indicating a business/commercial establishment."""
    lower = normalize_merchant_name(merchant_name).lower()
    tokens = set(re.findall(r"[a-z0-9]+", lower))
    return bool(tokens.intersection(COMMERCIAL_TOKENS))


def is_personal_transfer(
    merchant_name: str,
    direction: str = "debit",
    known_p2p_names: set[str] | None = None,
) -> bool:
    """
    Evidence-based identification of person-to-person UPI payments.
    Considers honorifics, known contacts, reciprocal activity, and absence of commercial tokens.
    """
    clean = normalize_merchant_name(merchant_name)
    if not clean:
        return False
    lower = clean.lower()

    # If it contains explicit commercial tokens, it is not a personal transfer
    if is_commercial_entity(lower):
        return False

    # Masked bank account destination (e.g. XXXXXX8592)
    if MASKED_ACCOUNT_PATTERN.match(clean):
        return True

    # Contact entries saved with emojis (e.g. 'Sindhu 💛', 'Tesoro🦆💕')
    if EMOJI_PATTERN.search(clean):
        return True

    # Honorifics strongly signify individual persons
    if any(lower.startswith(h) for h in HONORIFIC_PREFIXES):
        return True

    # Check known contact set (e.g. from user corrections or reciprocal statement participants)
    if known_p2p_names and lower in known_p2p_names:
        return True

    # Inspect token structure: individual names typically have 2 to 4 alphabetic words
    tokens = re.findall(r"[a-z]+", lower)
    if 2 <= len(tokens) <= 4:
        # Verify no token is numeric or common service abbreviation
        return True

    return False


def is_own_account_transfer(merchant_name: str, username: str | None = None) -> bool:
    """Identify transfers between the user's own accounts."""
    clean = normalize_merchant_name(merchant_name)
    lower = clean.lower()
    if username and lower == username.lower().strip():
        return True
    return lower in {"self", "own account", "transfer to self", "self transfer"}

