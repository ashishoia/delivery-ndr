"""Conversation logic: pure functions, no network, so it is easy to test."""
import re, datetime as dt
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
def today(): return dt.datetime.now(IST).date()
def mask(s): return re.sub(r"\d{6,}", "[NUM]", s)
def core_mask(t): return mask(t)
def has(p, t): return re.search(p, t, re.I) is not None

def lang(t):
    if has(r"[\u0B80-\u0BFF]", t): return "ta"
    if has(r"[\u0900-\u097F]", t): return "hi"
    if has(r"\b(hai|hain|nahi|kal|parso|karo|kya|theek|haan|mera|ghar)\b", t): return "hinglish"
    return "en"

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
SLOTS = [("morning", r"morning|subah|सुबह|காலை"), ("afternoon", r"afternoon|dopahar|दोपहर|மதியம்"),
         ("evening", r"evening|shaam|sham|शाम|மாலை")]

def slot_in(t):
    m = re.search(r"\b(\d{1,2})(?::\d\d)?\s*(am|pm)\b", t, re.I)
    if m:
        h = int(m[1]) % 12 + (12 if m[2].lower() == "pm" else 0)
        return "morning" if h < 12 else "afternoon" if h < 17 else "evening"
    return next((s for s, p in SLOTS if has(p, t)), None)

def offset_in(t):
    """Days from today for '2 days later', '24-12-2026', '24 dec' or 'thursday'."""
    now = today()
    m = re.search(r"\b(\d|one|two|three)\s*(?:days?|din)\s*(?:later|after|baad)|\b(?:in|after)\s+(\d|one|two|three)\s*days?", t, re.I)
    if m:
        n = (m[1] or m[2]).lower()
        return {"one": 1, "two": 2, "three": 3}.get(n) or int(n)
    m = re.search(r"\b(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{4}))?\b", t)
    w = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(jan|dec)", t, re.I)
    if m or w:
        d, mon = (int(m[1]), int(m[2])) if m else (int(w[1]), {"jan": 1, "dec": 12}[w[2].lower()])
        year = int(m[3]) if m and m[3] else now.year + (mon < now.month)
        try: return (dt.date(year, mon, d) - now).days
        except ValueError: return None
    for i, name in enumerate(DAYS):
        if has(rf"\b{name}\b", t): return (i - now.weekday()) % 7

def understand(t):
    if has(r"^\W*(stop|unsubscribe)\W*$|band karo|मैसेज मत|நிறுத்து", t): return {"action": "opt_out"}
    if has(r"discount|refund|free|offer|छूट|रिफंड|தள்ளுபடி", t): return {"action": "no_promise"}
    if has(r"idiot|useless|pagal|bakwas|stupid|बेकार|पागल|முட்டாள்", t): return {"action": "close_politely"}
    if has(r"nobody called|no (delivery )?call|didn'?t (come|call)|never came|without visiting|fake (delivery|attempt)|not responding|refused to deliver|third time|\bwas available\b(?! to)|call nahi aaya|आया ही नहीं", t):
        return {"action": "complaint"}
    online = has(r"online|prepaid|upi|ऑनलाइन|ஆன்லைன்|ஆன்லைனில்", t)
    if has(r"already paid|how much|is my order prepaid|pay again|payment method", t) or (
            not online and has(r"can i pay|by card|don'?t have cash|no cash|cash nahi|कैश नहीं", t)):
        return {"action": "payment_info"}
    pin = re.search(r"(?<!\d)\d{5,7}(?!\d)", t)
    if pin:
        body = re.sub(r"^.*?(wrong|galat hai|गलत है|தவறு)[.।,]?\s*(it is)?\s*", "", t[:pin.start()], flags=re.I)
        body = re.sub(r"[,\s]*(pincode|pin code|पिनकोड|பின்கோடு)\W*$", "", body, flags=re.I).strip(" ,.")
        line, _, mark = body.rpartition(",")
        mark = re.sub(r"^\s*(near)\s+|\s*(ke paas|के पास|அருகில்)\s*$", "", mark, flags=re.I).strip()
        return {"action": "address_update", "line1": line.strip() or body, "landmark": mark, "pincode": pin[0]}
    if has(r"online|prepaid|upi|ऑनलाइन|ஆன்லைன்", t): return {"action": "prepaid"}
    if has(r"never ordered|not the person|not mine|didn'?t order|wrong person|cancel|don'?t want|don'?t need|changed my mind|by mistake|somewhere else|return (the|my)|refuse|damaged|wrong product|not what i ordered|no longer|don'?t deliver|nahi chahiye|mera order nahi|order nahi|नहीं चाहिए|ऑर्डर नहीं|வேண்டாம்|ஆர்டர் செய்யவில்லை", t):
        return {"action": "rto"}
    day = offset_in(t)
    if day is None:
        day = next((n for n, p in [
            (2, r"day after|parso|परसों|நாளை மறுநாள்"),
            (3, r"3 days|teen din|तीन दिन|3 நாள"),
            (1, r"tomm?orr?ow|\bkal\b|कल|நாளை"),
            (0, r"today|\baaj\b.*(deliver|bhej)|आज|இன்று")] if has(p, t)), None)
    if day is not None: return {"action": "reattempt", "day_offset": day, "slot": slot_in(t)}
    if has(r"\bad+res+|\bpata\b.*(galat|badal|change)|naya pata|पता(?!\s*नहीं)|முகவரி", t):
        return {"action": "ask_address"}
    if has(r"where is|order status|tracking|track\b|when will i|out for delivery|why .*(delay|unsuccessful|fail)|next (delivery )?attempt", t):
        return {"action": "track"}
    if has(r"not (at )?home|in the office|nobody was|travell?ing|couldn'?t hear|sleeping|\bbusy\b|gone outside|not available|ghar (par|pe) nahi|घर पर नहीं", t):
        return {"action": "ask_when"}
    if has(r"behind the|opposite|landmark|difficult to find|couldn'?t find|call me|neighbou?r|security guard|reception|doorbell|contact me|come after|before (arriving|coming|delivery)|leave (it|the parcel)|\boffice\b", t):
        return {"action": "instruction", "note": core_mask(t)[:150]}
    if slot_in(t) and not has(r"reschedule", t): return {"action": "slot_only", "slot": slot_in(t)}
    if has(r"reschedule|try again|attempt .*again|re-?deliver|i want my order|deliver it|do it later|\bagain\b", t):
        return {"action": "ask_when"}
    if has(r"customer support|talk to|human|agent'?s? number|executive|\bhelp\b|genuine|what is ndr|why did i receive", t):
        return {"action": "handoff"}
    if has(r"thank|shukriya|dhanyavaad|dhanyavad|धन्यवाद|நன்றி", t): return {"action": "thanks"}
    if has(r"^\W*(hi+|hello|hey|namaste|namaskar|vanakkam|नमस्ते|வணக்கம்)\W*$", t): return {"action": "greet"}
    if slot_in(t): return {"action": "slot_only", "slot": slot_in(t)}
    return {"action": "redirect"}

def is_yes(t): return has(r"^\W*(yes|ok|okay|correct|haan|ha\b|sahi|हाँ|हां|ஆம்|சரி)", t)

SAY = {  # ask, confirm, done, stop, sorry, no_offer, back
 "en": ["Your {brand} delivery failed. Reply with a day and slot, a corrected address with landmark and pincode, ONLINE to pay now, or CANCEL. STOP opts out.", "Please confirm: {x}. Reply YES.", "Done, noted: {x}.", "You are opted out. We will not message again.", "Sorry for the trouble. Our team can help if you need it.", "I can't offer discounts or refunds. I can reschedule or return the parcel.", "I can only help with this delivery. Which day and slot suit you?"],
 "hinglish": ["Aapki {brand} delivery nahi ho payi. Din aur time, sahi address (landmark, pincode), ONLINE payment, ya CANCEL likhein. STOP se messages band.", "Confirm karein: {x}. YES likhein.", "Ho gaya: {x}.", "Ab aapko message nahi aayega.", "Takleef ke liye sorry. Zarurat ho to hamari team madad karegi.", "Discount ya refund nahi de sakte. Dobara delivery ya return ho sakta hai.", "Main sirf is delivery mein madad kar sakta hoon. Kaunsa din aur time?"],
 "hi": ["आपकी {brand} डिलीवरी नहीं हो पाई। दिन और समय, सही पता (लैंडमार्क, पिनकोड), ONLINE या CANCEL लिखें। संदेश बंद करने के लिए STOP।", "कृपया पुष्टि करें: {x}। हाँ लिखें।", "हो गया: {x}।", "अब आपको संदेश नहीं भेजे जाएँगे।", "असुविधा के लिए खेद है। ज़रूरत हो तो हमारी टीम मदद करेगी।", "हम छूट या रिफंड नहीं दे सकते। दोबारा डिलीवरी या वापसी हो सकती है।", "मैं सिर्फ़ इस डिलीवरी में मदद कर सकता हूँ। कौन सा दिन और समय?"],
 "ta": ["உங்கள் {brand} டெலிவரி நடக்கவில்லை. நாள் மற்றும் நேரம், சரியான முகவரி (பின்கோடு), ONLINE அல்லது CANCEL என அனுப்புங்கள். நிறுத்த STOP.", "உறுதிப்படுத்துங்கள்: {x}. ஆம் என அனுப்புங்கள்.", "பதிவு செய்யப்பட்டது: {x}.", "இனி செய்திகள் அனுப்பப்படாது.", "சிரமத்திற்கு வருந்துகிறோம். தேவைப்பட்டால் எங்கள் குழு உதவும்.", "தள்ளுபடி அல்லது பணத்திருப்பம் தர இயலாது. மீண்டும் டெலிவரி அல்லது திருப்பி அனுப்பலாம்.", "இந்த டெலிவரி பற்றி மட்டுமே உதவ முடியும். எந்த நாள், நேரம்?"]}

ASK_PIN = {'en': "That pincode doesn't work. Please send the correct 6-digit pincode.", 'hinglish': 'Yeh pincode sahi nahi hai. 6 digit ka sahi pincode bhejein.', 'hi': 'यह पिनकोड सही नहीं है। सही 6 अंकों का पिनकोड भेजें।', 'ta': 'இந்த பின்கோடு சரியல்ல. சரியான 6 இலக்க பின்கோடை அனுப்புங்கள்.'}

RANGE = {"en": "We can deliver from today up to 3 days ahead, not on Sunday. Which day and slot?",
 "hinglish": "Delivery aaj se 3 din tak ho sakti hai, Sunday ko nahi. Kaunsa din aur time?",
 "hi": "डिलीवरी आज से 3 दिन तक हो सकती है, रविवार को नहीं। कौन सा दिन और समय?",
 "ta": "இன்று முதல் 3 நாட்களுக்குள் டெலிவரி செய்யலாம், ஞாயிறு இல்லை. எந்த நாள், நேரம்?"}

WHEN = {"en": "Sure. Morning, afternoon or evening?", "hinglish": "Theek hai. Subah, dopahar ya shaam?",
 "hi": "ठीक है। सुबह, दोपहर या शाम?", "ta": "சரி. காலை, மதியம் அல்லது மாலை?"}

# order: not reachable, address, future date, refused, COD not ready
CODES = ["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED", "CUSTOMER_REFUSED", "COD_NOT_READY"]
OPEN = {
 "en": ("Your {brand} order ({item}) could not be delivered.", "Reply CANCEL to return it, or STOP to opt out.",
        ["We couldn't reach you. Which day and slot suit you?", "There was an address problem. Send the full address, landmark and pincode.", "You asked for a later delivery. Which day and slot?", "The delivery was refused. If you still want it, send a day and slot.", "Payment wasn't ready. Reply ONLINE to pay now, or send a day and slot."]),
 "hinglish": ("Aapka {brand} order ({item}) deliver nahi ho paya.", "Return ke liye CANCEL, messages band karne ke liye STOP.",
        ["Aapse contact nahi ho paya. Kaunsa din aur time?", "Address mein dikkat thi. Poora address, landmark aur pincode bhejein.", "Aapne baad mein delivery maangi thi. Kaunsa din aur time?", "Delivery mana hui thi. Chahiye to din aur time bhejein.", "Payment ready nahi thi. ONLINE likhein, ya din aur time bhejein."]),
 "hi": ("आपका {brand} ऑर्डर ({item}) डिलीवर नहीं हो पाया।", "वापसी के लिए CANCEL, संदेश बंद करने के लिए STOP।",
        ["आपसे संपर्क नहीं हो पाया। कौन सा दिन और समय?", "पते में समस्या थी। पूरा पता, लैंडमार्क और पिनकोड भेजें।", "आपने बाद में डिलीवरी माँगी थी। कौन सा दिन और समय?", "डिलीवरी से मना किया गया था। चाहिए तो दिन और समय भेजें।", "भुगतान तैयार नहीं था। ONLINE लिखें, या दिन और समय भेजें।"]),
 "ta": ("உங்கள் {brand} ஆர்டர் ({item}) டெலிவரி ஆகவில்லை.", "திருப்பி அனுப்ப CANCEL, செய்திகளை நிறுத்த STOP.",
        ["உங்களைத் தொடர்பு கொள்ள முடியவில்லை. எந்த நாள், நேரம்?", "முகவரியில் சிக்கல். முழு முகவரி, பின்கோடு அனுப்புங்கள்.", "பின்னர் டெலிவரி கேட்டீர்கள். எந்த நாள், நேரம்?", "டெலிவரி மறுக்கப்பட்டது. வேண்டுமென்றால் நாள், நேரம் அனுப்புங்கள்.", "பணம் தயாராக இல்லை. ONLINE அல்லது நாள், நேரம் அனுப்புங்கள்."])}

def opening(lang, ndr):
    head, tail, asks = OPEN[lang]
    code = ndr.get("reason_code")
    item = ", ".join(i["name"] for i in ndr.get("items", [])) or "parcel"
    return f"{head.format(brand=ndr['brand'], item=item)} {asks[CODES.index(code) if code in CODES else 0]} {tail}"

LANG_ASK = "Which language shall we continue in: English, Hinglish, हिंदी (Hindi) or தமிழ் (Tamil)?"
CHOICE = {"english": "en", "hinglish": "hinglish", "hindi": "hi", "हिंदी": "hi", "tamil": "ta", "தமிழ்": "ta"}

ASK_ADDR = {"en": "Sure. Send the new address in one message: house number and street, a landmark, and the 6-digit pincode.",
 "hinglish": "Theek hai. Naya address ek message mein bhejein: ghar number, gali, landmark aur 6 digit pincode.",
 "hi": "ठीक है। नया पता एक संदेश में भेजें: मकान नंबर, गली, लैंडमार्क और 6 अंकों का पिनकोड।",
 "ta": "சரி. புதிய முகவரியை ஒரே செய்தியில் அனுப்புங்கள்: வீட்டு எண், தெரு, அடையாளம், 6 இலக்க பின்கோடு."}

def T(en, hl, hi, ta): return {"en": en, "hinglish": hl, "hi": hi, "ta": ta}
ASK_WHEN = T("No problem. Which day and slot (morning, afternoon or evening) shall we try again?", "Koi baat nahi. Kaunsa din aur time (subah, dopahar, shaam) try karein?", "कोई बात नहीं। कौन सा दिन और समय (सुबह, दोपहर, शाम) चुनें?", "பரவாயில்லை. எந்த நாள், நேரம் (காலை, மதியம், மாலை)?")
ASK_DAY = T("Got the time. Which day suits you?", "Time note kar liya. Kaunsa din?", "समय नोट किया। कौन सा दिन?", "நேரம் பதிவு. எந்த நாள்?")
NOTED = T("Noted, I'll pass that to the courier if policy allows. Which day and slot shall we deliver?", "Note kar liya, policy allow kare to courier ko bata denge. Kaunsa din aur time?", "नोट कर लिया, नीति अनुमति दे तो कूरियर को बताएँगे। कौन सा दिन और समय?", "பதிவு செய்தோம், கொள்கை அனுமதித்தால் கூரியருக்கு தெரிவிப்போம். எந்த நாள், நேரம்?")
HOLD = T("I've passed this to our team, and they will contact you.", "Maine yeh hamari team ko bhej diya hai, woh aapse sampark karenge.", "मैंने यह हमारी टीम को भेज दिया है, वे आपसे संपर्क करेंगे।", "இதை எங்கள் குழுவிடம் தெரிவித்துள்ளேன், அவர்கள் தொடர்பு கொள்வார்கள்.")
THANKS = T("You're welcome! Reply any time if you need to change the delivery.", "Welcome! Delivery badalni ho to kabhi bhi likhein.", "स्वागत है! डिलीवरी बदलनी हो तो लिखें।", "நன்றி! டெலிவரியை மாற்ற எப்போது வேண்டுமானாலும் எழுதுங்கள்.")

def step(c, text):
    """c: conversation dict. Returns (reply, action_to_write_or_None)."""
    if c.get("closed"): return None, None
    pick = CHOICE.get(text.strip(" .!").lower())
    if pick and c.get("ndr"):
        c["lang"] = c["chosen"] = pick
        return opening(pick, c["ndr"]), None
    u = understand(text)
    c["lang"] = c.get("chosen") or (c["lang"] if is_yes(text) else lang(text))
    L = SAY[c["lang"]]
    a = u["action"]
    if a == "opt_out":
        c["closed"] = True; return L[3], u
    if c.get("pending") and is_yes(text):
        p = c.pop("pending"); c["closed"] = True
        return L[2].format(x=describe(p)), p
    if a == "close_politely":
        c["closed"] = True; return L[4], None
    if a == "no_promise": return L[5], None
    if a == "ask_address": c.pop("pending", None); return ASK_ADDR[c["lang"]], None
    flag = {"complaint": "needs_ops", "handoff": "needs_ops"}.get(a)
    if flag: c["flag"] = flag; return HOLD[c["lang"]], None
    if a in ("track", "payment_info"): c["lookup"] = a; return None, None
    if a == "ask_when": return ASK_WHEN[c["lang"]], None
    if a == "thanks": return THANKS[c["lang"]], None
    if a == "greet": return (opening(c["lang"], c["ndr"]) if c.get("ndr") else L[6]), None
    if a == "instruction":
        c.setdefault("notes", []).append(u["note"])
        if slot_in(text): c["slot"] = slot_in(text)
        return NOTED[c["lang"]], None
    if a == "slot_only" and "day" not in c: c["slot"] = u["slot"]; return ASK_DAY[c["lang"]], None
    if a == "slot_only": a = "redirect"
    if a == "redirect" and "day" in c and slot_in(text):  # slot sent after the day
        u, a = {"action": "reattempt", "day_offset": c["day"], "slot": slot_in(text)}, "reattempt"
    if a == "redirect": return L[6], None
    if a == "reattempt":
        d = today() + dt.timedelta(u["day_offset"])
        if not 0 <= u["day_offset"] <= 3 or d.weekday() == 6:
            c.pop("pending", None); return RANGE[c["lang"]], None
        u["slot"] = u["slot"] or c.get("slot"); u["note"] = "; ".join(c.get("notes", []))[:200]
        if not u["slot"]:
            c["day"] = u["day_offset"]; c.pop("pending", None); return WHEN[c["lang"]], None
        u["date"] = d.isoformat()
    if a == "address_update":
        old = c.pop("partial", None)
        if old and not re.search(r"\d", u["line1"]): u = {**old, "pincode": u["pincode"]}
        if len(u["pincode"]) != 6:
            c["partial"] = u; c.pop("pending", None)
            return ASK_PIN[c["lang"]], None
    c["pending"] = u
    return L[1].format(x=describe(u)), None

def describe(u):
    return " | ".join(str(v) for k, v in u.items() if k != "day_offset" and v)
