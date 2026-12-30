import { createContext, useContext } from "react";

// Hindi for the screens that matter most: access, Help, SOS and the beta notice. The English text
// is the key, so anything not listed here simply stays in English.
// These translations have not been checked by a native speaker yet.
const HINDI = {
  // access
  "Enter the access code you were given.": "आपको दिया गया एक्सेस कोड डालें।",
  "Access code": "एक्सेस कोड",
  "Show": "दिखाएँ",
  "Hide": "छिपाएँ",
  "Continue": "आगे बढ़ें",
  "Checking…": "जाँच हो रही है…",
  "A valid beta access code is required.": "यह एक्सेस कोड सही नहीं है",
  "Get Started": "शुरू करें",
  "Know your mountain road": "अपनी पहाड़ी सड़क को जानें",
  "Weather on the road": "सड़क पर मौसम",
  "Road map and risk": "सड़क का नक्शा और जोखिम",
  "Listed help nearby": "आस-पास की मदद",

  // beta notice and feedback
  "Beta: please read": "बीटा: कृपया पढ़ें",
  "Beta test version": "बीटा परीक्षण संस्करण",
  "PahadLink is experimental and may be wrong.": "PahadLink अभी प्रयोग के दौर में है और इसकी जानकारी गलत हो सकती है।",
  "Official warnings, road closures, landslide records and bus times are not connected yet.":
    "सरकारी चेतावनियाँ, सड़क बंद होने की जानकारी, भूस्खलन के रिकॉर्ड और बस का समय अभी इसमें उपलब्ध नहीं हैं।",
  "Risk information may be incomplete. Ask locally before you travel.":
    "जोखिम की जानकारी अधूरी हो सकती है। यात्रा से पहले स्थानीय लोगों से पूछें।",
  "This is not an emergency service. It cannot alert anyone. Call 112.":
    "यह आपातकालीन सेवा नहीं है। यह किसी को सूचना नहीं भेजता। 112 पर कॉल करें।",
  "Experimental. Warnings and closures are not connected. Not an emergency service.":
    "प्रयोगात्मक। चेतावनियाँ और बंद सड़कों की जानकारी उपलब्ध नहीं। यह आपातकालीन सेवा नहीं है।",
  "Details and feedback": "विवरण और सुझाव",
  "About this beta": "इस बीटा के बारे में",
  "What we store": "हम क्या सहेजते हैं",
  "Help requests are saved with a position rounded to about 1 km, and reports and feedback as you send them. No name or phone number is asked for.":
    "मदद के अनुरोध लगभग 1 किमी तक गोल की गई जगह के साथ सहेजे जाते हैं। रिपोर्ट और सुझाव वैसे ही सहेजे जाते हैं जैसे आप भेजते हैं। नाम या फ़ोन नंबर नहीं माँगा जाता।",
  "Send feedback": "सुझाव भेजें",
  "Was PahadLink useful?": "क्या PahadLink उपयोगी लगा?",
  "Yes": "हाँ",
  "Partly": "कुछ हद तक",
  "No": "नहीं",
  "What was wrong, missing or confusing?": "क्या गलत, अधूरा या समझने में कठिन लगा?",
  "Please don't write names, phone numbers or an emergency here.": "यहाँ नाम, फ़ोन नंबर या आपातकालीन संदेश न लिखें।",
  "Sending…": "भेजा जा रहा है…",
  "Thank you. Your feedback was saved.": "धन्यवाद। आपका सुझाव सहेज लिया गया है।",
  "Write another": "एक और लिखें",

  // waiting and errors
  "Waking the server. The first load can take a little while…": "सर्वर शुरू हो रहा है। पहली बार थोड़ा समय लग सकता है…",
  "Your phone is offline. What you see may be old. Calls to 112 may still work.":
    "आपका फ़ोन ऑफ़लाइन है। दिख रही जानकारी पुरानी हो सकती है। 112 पर कॉल फिर भी लग सकती है।",
  "That didn't work": "यह नहीं हो पाया",
  "Try again": "फिर कोशिश करें",
  "Back": "वापस",
  "Close": "बंद करें",
  "your phone is offline": "आपका फ़ोन ऑफ़लाइन है",
  "the PahadLink server isn't reachable. Check your connection and try again":
    "PahadLink सर्वर से संपर्क नहीं हो पाया। इंटरनेट जाँचें और फिर कोशिश करें",
  "the connection dropped, so we can't tell whether it was saved. Send it again only if you need to":
    "कनेक्शन टूट गया, इसलिए पता नहीं कि यह सहेजा गया या नहीं। ज़रूरत हो तभी दोबारा भेजें",
  "The database isn't available right now. Try again shortly.": "डेटाबेस अभी उपलब्ध नहीं है। थोड़ी देर बाद फिर कोशिश करें",

  // emergency numbers
  "Call": "कॉल करें",
  "Police, fire, ambulance": "पुलिस, दमकल, एम्बुलेंस",
  "Ambulance": "एम्बुलेंस",

  // help
  "Get Help": "मदद लें",
  "What do you need help with?": "आपको किस तरह की मदद चाहिए?",
  "Vehicle Breakdown": "गाड़ी खराब",
  "Puncture": "पंचर",
  "Fuel Delivery": "ईंधन",
  "Battery Problems": "बैटरी की समस्या",
  "Accident": "दुर्घटना",
  "Medical Emergency": "मेडिकल इमरजेंसी",
  "Road Blocked": "सड़क बंद",
  "Other Help": "अन्य मदद",
  "Your Location": "आपकी जगह",
  "Getting your location…": "आपकी जगह पता की जा रही है…",
  "From your phone": "आपके फ़ोन से मिली जगह",
  "We don't know where you are": "हमें नहीं पता कि आप कहाँ हैं",
  "Location permission is off. Distances will be from Almora town, not from you.":
    "लोकेशन की अनुमति बंद है। दूरी आपसे नहीं, अल्मोड़ा शहर से बताई जाएगी।",
  "Your phone couldn't find its position. Distances will be from Almora town, not from you.":
    "फ़ोन अपनी जगह पता नहीं कर पाया। दूरी आपसे नहीं, अल्मोड़ा शहर से बताई जाएगी।",
  "Find Help": "मदद खोजें",
  "Send Report": "रिपोर्ट भेजें",
  "Searching…": "खोज जारी है…",
  "PahadLink lists nearby help. It does not contact anyone for you. Your request is saved with a position rounded to about 1 km.":
    "PahadLink केवल आस-पास की मदद की सूची दिखाता है। यह आपकी ओर से किसी से संपर्क नहीं करता। आपका अनुरोध लगभग 1 किमी तक गोल की गई जगह के साथ सहेजा जाता है।",
  "Nearest listed help": "सूची में सबसे नज़दीकी मदद",
  "PahadLink has not contacted anyone. Call the provider or an emergency number yourself.":
    "PahadLink ने किसी से संपर्क नहीं किया है। सेवा देने वाले को या आपातकालीन नंबर पर खुद कॉल करें।",
  "This is not the kind of help you asked for. None of that kind is listed nearby.":
    "यह वह मदद नहीं है जो आपने माँगी थी। वैसी कोई मदद आस-पास की सूची में नहीं है।",
  "No help is listed nearby": "आस-पास कोई मदद सूची में नहीं है",
  "Nobody has been contacted.": "किसी से संपर्क नहीं किया गया है।",
  "Report saved": "रिपोर्ट सहेज ली गई",
  "Other testers on this road will see it as an unverified report. No authority has been told.":
    "इस सड़क के दूसरे परीक्षक इसे अपुष्ट रिपोर्ट के रूप में देखेंगे। किसी अधिकारी को सूचना नहीं दी गई है।",
  "Send another request": "एक और अनुरोध भेजें",
  "km in a straight line": "किमी सीधी दूरी",
  "Hours": "समय",
  "Checked by PahadLink": "PahadLink ने जाँचा है",
  "Listed on OpenStreetMap, not checked by us": "OpenStreetMap की सूची से, हमने जाँचा नहीं है",
  "Not verified": "पुष्टि नहीं हुई",
  "Show on map": "नक्शे पर देखें",
  "no phone listed": "फ़ोन नंबर नहीं है",

  // SOS
  "Emergency SOS": "आपातकालीन SOS",
  "In danger? Call directly:": "खतरे में हैं? सीधे कॉल करें:",
  "This button does not alert anyone. It only lists nearby hospitals and clinics.":
    "यह बटन किसी को सूचना नहीं भेजता। यह केवल आस-पास के अस्पताल और क्लिनिक दिखाता है।",
  "Press and hold for 3 seconds": "3 सेकंड तक दबाकर रखें",
  "Release to cancel": "रद्द करने के लिए छोड़ दें",
  "Looking up nearby help. Don't wait for this: call now.": "आस-पास की मदद खोजी जा रही है। इसका इंतज़ार न करें, अभी कॉल करें।",
  "Couldn't look up help. Call now": "मदद नहीं खोज पाए। अभी कॉल करें",
  "Call now. Nobody has been contacted": "अभी कॉल करें। किसी से संपर्क नहीं किया गया है",
  "Your location is unknown. The distance is from Almora town: tell the operator where you really are.":
    "आपकी जगह पता नहीं है। दूरी अल्मोड़ा शहर से है। ऑपरेटर को बताएँ कि आप असल में कहाँ हैं।",

  // navigation
  "Home": "होम",
  "Map": "नक्शा",
  "Help": "मदद",
  "About": "जानकारी",
};

const KEY = "pahadlink.language";

export function savedLanguage() {
  let saved = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch { /* blocked: use the phone's language */ }
  return saved || (navigator.language?.toLowerCase().startsWith("hi") ? "hi" : "en");
}

export function saveLanguage(language) {
  try {
    localStorage.setItem(KEY, language);
  } catch { /* lasts until the page is closed */ }
}

export const Language = createContext({ language: "en", toggle: () => {} });

export function useText() {
  const { language } = useContext(Language);
  return (text) => (language === "hi" && HINDI[text]) || text;
}
