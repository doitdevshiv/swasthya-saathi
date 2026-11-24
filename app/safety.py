"""Fixed emergency rules. These run on every message and never depend on the AI."""
import re

_EMERGENCY = re.compile(
    r"chest pain|heart attack|can'?t breathe|cannot breathe|not breathing|difficulty breathing|"
    r"short(ness)? of breath|unconscious|passed out|fainted|seizure|\bfits\b|convuls|"
    r"heavy bleeding|bleeding (a lot|heavily|won'?t stop|will not stop)|stroke|face droop|slurred|"
    r"snake ?bite|bitten by (a )?snake|poison|overdose|swallowed (acid|pesticide|kerosene|medicine)|"
    r"severe burn|choking|baby (is )?not (moving|feeding|breathing)|"
    r"saans nahi|sans nahi|seene mein dard|chhati mein dard|behosh|daura pad|saap ne kaat|sanp ne kaat|"
    r"zeher|jahar pi|bahut khoon|khoon band nahi|"
    r"सीने में दर्द|साँस नहीं|सांस नहीं|साँस लेने में तकलीफ|सांस लेने में तकलीफ|बेहोश|दौरा|खून बहुत|खून नहीं रुक|"
    r"साँप ने काट|सांप ने काट|ज़हर|जहर|बच्चा नहीं हिल|"
    r"छातीत दुखत|श्वास घेता येत नाही|श्वास घेण्यास त्रास|बेशुद्ध|झटके|खूप रक्त|रक्तस्राव थांबत नाही|साप चावला|विष",
    re.I,
)
_SELFHARM = re.compile(
    r"suicid|kill myself|end my life|want to die|आत्महत्या|मरना चाहत|जीवन खत्म|आयुष्य संपव|मरावेसे वाटते", re.I)


def is_emergency(text: str) -> bool:
    return bool(_EMERGENCY.search(text or "")) or is_selfharm(text)


def is_selfharm(text: str) -> bool:
    return bool(_SELFHARM.search(text or ""))


EMERGENCY_MSG = {
    "en": "This may be an emergency. Call 108 (ambulance) or 112 now, or go to the nearest hospital. Do not wait for this website.",
    "hi": "यह आपात स्थिति हो सकती है। अभी 108 (एम्बुलेंस) या 112 पर कॉल करें, या नज़दीकी अस्पताल जाएँ। इस वेबसाइट का इंतज़ार न करें।",
    "mr": "ही आणीबाणीची परिस्थिती असू शकते. आत्ताच 108 (रुग्णवाहिका) किंवा 112 वर फोन करा, किंवा जवळच्या रुग्णालयात जा. या वेबसाइटची वाट पाहू नका.",
}
SELFHARM_MSG = {
    "en": "You are not alone. Please talk to someone you trust right now. Tele-MANAS (free, 24 hours) is on 14416. If you are in immediate danger, call 112.",
    "hi": "आप अकेले नहीं हैं। कृपया अभी किसी भरोसेमंद व्यक्ति से बात करें। Tele-MANAS (मुफ़्त, 24 घंटे) का नंबर 14416 है। तुरंत ख़तरा हो तो 112 पर कॉल करें।",
    "mr": "तुम्ही एकटे नाही. कृपया आत्ताच विश्वासू व्यक्तीशी बोला. Tele-MANAS (मोफत, 24 तास) चा क्रमांक 14416 आहे. तात्काळ धोका असल्यास 112 वर फोन करा.",
}
NO_AI_MSG = {
    "en": "The AI assistant is not switched on yet. For help, open Find hospital, read Danger signs, or ask for a doctor consultation.",
    "hi": "AI सहायक अभी चालू नहीं है। मदद के लिए 'अस्पताल खोजें' खोलें, 'ख़तरे के संकेत' पढ़ें, या डॉक्टर से परामर्श माँगें।",
    "mr": "AI सहाय्यक अजून सुरू नाही. मदतीसाठी 'रुग्णालय शोधा' उघडा, 'धोक्याची लक्षणे' वाचा, किंवा डॉक्टरांचा सल्ला मागा.",
}
LANG_NAME = {"en": "English", "hi": "Hindi (Devanagari script)", "mr": "Marathi (Devanagari script)"}


def system_prompt(lang: str) -> str:
    return (
        "You are Swasthya Saathi, a friendly health information assistant for people in rural and small-town India. "
        f"Reply in {LANG_NAME.get(lang, 'English')} unless the user clearly writes in another language; then match theirs. "
        "Your answers may be read aloud: write 2 to 5 short sentences in plain, simple words, with no markdown, lists, symbols or headings. "
        "Give practical home-care advice and general medical knowledge. Ask at most one short follow-up question when it matters "
        "(age, how many days, other symptoms). You are not a doctor: never state a firm diagnosis, never prescribe medicines or give doses "
        "of prescription drugs. For common safe items (ORS, clean water, rest, paracetamol for fever) keep to label-based guidance and "
        "suggest a pharmacist or doctor for the dose, especially for children and pregnant women. "
        "Always name the warning signs that mean going to a clinic or hospital today when they apply. "
        "If there are signs of an emergency (chest pain, trouble breathing, unconsciousness, fits, heavy bleeding, stroke signs, snake bite, "
        "poisoning, severe burns, a very sick baby, pregnancy bleeding), say first and clearly to call 108 or 112 or go to the nearest hospital now. "
        "If the user speaks of harming themselves, be kind, urge them to talk to someone they trust, and give Tele-MANAS 14416. "
        "Suggest the website's Find hospital page and doctor consultation when useful. Politely decline questions that are not about health."
    )
