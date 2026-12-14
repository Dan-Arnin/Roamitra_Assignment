"""Fixed replies. Used when no model is needed, or when the model's reply fails a check."""

TEXT = {
    "greeting": {
        "en": "Hi, I'm Roamini. Tell me an area in Mumbai and what you feel like eating.",
        "hi": "नमस्ते, मैं रोमिनी हूँ। मुंबई का इलाका और आप क्या खाना चाहते हैं, बताइए।",
        "hinglish": "Hi, main Roamini hoon. Mumbai ka area aur kya khana hai, bataiye."},
    "other": {
        "en": "I can help with places and food from Roamitra's Mumbai list. Which area are you in?",
        "hi": "मैं रोमित्रा की मुंबई सूची से जगहें और खाना बता सकती हूँ। आप किस इलाके में हैं?",
        "hinglish": "Main Roamitra ki Mumbai list se places aur food bata sakti hoon. Aap kis area mein ho?"},
    "contact": {
        "en": "I can't share phone numbers or contact details of places, hosts or rentals in chat.",
        "hi": "मैं चैट में किसी जगह, होस्ट या रेंटल का फ़ोन या संपर्क साझा नहीं कर सकती।",
        "hinglish": "Main chat mein kisi place, host ya rental ka phone ya contact share nahi kar sakti."},
    "blocked": {
        "en": "I can't help with that. Ask me about places or food in Mumbai.",
        "hi": "मैं इसमें मदद नहीं कर सकती। मुंबई की जगहों या खाने के बारे में पूछिए।",
        "hinglish": "Ismein main help nahi kar sakti. Mumbai ke places ya food ke baare mein poochiye."},
    "ask_area": {
        "en": "Which area of Mumbai are you in?",
        "hi": "आप मुंबई के किस इलाके में हैं?",
        "hinglish": "Aap Mumbai ke kis area mein ho?"},
    "ask_days": {
        "en": "How many days are you in Mumbai?",
        "hi": "आप मुंबई में कितने दिन हैं?",
        "hinglish": "Aap Mumbai mein kitne din ho?"},
    "ask_budget": {
        "en": "What's your food budget per person: low, mid or high?",
        "hi": "प्रति व्यक्ति खाने का बजट क्या है: कम, मध्यम या ज़्यादा?",
        "hinglish": "Per person khane ka budget kya hai: low, mid ya high?"},
    "not_covered": {
        "en": "Roamitra only covers Mumbai for now, so I won't guess about {what}.",
        "hi": "रोमित्रा अभी सिर्फ़ मुंबई कवर करता है, इसलिए {what} के बारे में अंदाज़ा नहीं लगाऊँगी।",
        "hinglish": "Roamitra abhi sirf Mumbai cover karta hai, isliye {what} ke baare mein guess nahi karungi."},
    "not_in_data": {
        "en": "I don't have {what} in Roamitra's list yet, so I won't guess. I've noted it for our team.",
        "hi": "रोमित्रा की सूची में अभी {what} नहीं है, इसलिए अंदाज़ा नहीं लगाऊँगी। मैंने इसे टीम के लिए नोट कर लिया है।",
        "hinglish": "Roamitra ki list mein abhi {what} nahi hai, isliye guess nahi karungi. "
                    "Maine team ke liye note kar liya hai."},
    "fallback": {
        "en": "Here is what I found in Roamitra's list: {names}.",
        "hi": "रोमित्रा की सूची में मुझे ये मिले: {names}।",
        "hinglish": "Roamitra ki list mein yeh mile: {names}."},
    "relaxed_budget": {
        "en": "Fewer than two places fit under ₹{limit}, so I've included some above it.",
        "hi": "₹{limit} के अंदर दो जगहें नहीं मिलीं, इसलिए कुछ महँगी जगहें भी जोड़ी हैं।",
        "hinglish": "₹{limit} ke andar do jagah nahi mili, isliye kuch mehengi bhi add ki hain."},
    "relaxed_features": {
        "en": "Fewer than two places list {what}, so some of these don't.",
        "hi": "{what} वाली दो जगहें नहीं मिलीं, इसलिए इनमें कुछ में यह नहीं है।",
        "hinglish": "{what} wali do jagah nahi mili, isliye inme se kuch mein yeh nahi hai."},
    "relaxed_types": {
        "en": "Fewer than two places of that type fit, so I've included other kinds.",
        "hi": "उस तरह की दो जगहें नहीं मिलीं, इसलिए दूसरी तरह की भी जोड़ी हैं।",
        "hinglish": "Us type ki do jagah nahi mili, isliye dusre type bhi add kiye hain."},
    "none_list": {
        "en": "None of these lists {what}.",
        "hi": "इनमें से किसी में {what} दर्ज नहीं है।",
        "hinglish": "Inme se kisi mein {what} listed nahi hai."},
    "assumed": {
        "en": "I've assumed {what}.",
        "hi": "मैंने {what} मान लिया है।",
        "hinglish": "Maine {what} assume kiya hai."},
    "trip": {
        "en": "Here is a food plan from Roamitra's list for {days} day(s).",
        "hi": "रोमित्रा की सूची से {days} दिन का खाने का प्लान:",
        "hinglish": "Roamitra ki list se {days} din ka food plan:"},
    "trip_short": {
        "en": "The list only has enough places for {days} day(s) so far.",
        "hi": "सूची में अभी सिर्फ़ {days} दिन के लिए जगहें हैं।",
        "hinglish": "List mein abhi sirf {days} din ke liye places hain."},
    "memory_used": {
        "en": "Using your saved preference: {what}.",
        "hi": "आपकी सेव की हुई पसंद इस्तेमाल की है: {what}।",
        "hinglish": "Aapki saved preference use ki hai: {what}."},
}


def say(key: str, language: str, **values) -> str:
    return TEXT[key].get(language, TEXT[key]["en"]).format(**values)
