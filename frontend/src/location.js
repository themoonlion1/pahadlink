// Almora town. Used only to have somewhere to search from when the phone gives no position.
// `approximate: true` means "this is not where you are": every screen must say so, and the
// server does not store it.
const PLACEHOLDER = { lat: 29.5935, lon: 79.6593, approximate: true };
const DENIED = 1;

const ask = (options) => new Promise((resolve, reject) => {
  navigator.geolocation.getCurrentPosition(resolve, reject, options);
});

async function fromPhone() {
  if (!navigator.geolocation) return { ...PLACEHOLDER, reason: "unavailable" };
  // A first GPS fix between hills often takes longer than ten seconds. If it fails, a recent or
  // network-based position is still far better than a placeholder.
  for (const options of [{ enableHighAccuracy: true, timeout: 14000, maximumAge: 60000 },
    { enableHighAccuracy: false, timeout: 5000, maximumAge: 600000 }]) {
    try {
      const { coords } = await ask(options);
      return { lat: coords.latitude, lon: coords.longitude, accuracy: coords.accuracy, approximate: false };
    } catch (error) {
      if (error.code === DENIED) return { ...PLACEHOLDER, reason: "denied" };
    }
  }
  return { ...PLACEHOLDER, reason: "unavailable" };
}

// Never waits longer than `limit`: an unanswered permission question would otherwise block forever.
export function getLocation(limit = 20000) {
  return Promise.race([
    fromPhone(),
    new Promise((resolve) => setTimeout(() => resolve({ ...PLACEHOLDER, reason: "unavailable" }), limit)),
  ]);
}

export function accuracyText(metres) {
  if (metres == null) return "";
  return metres < 1000 ? `± ${Math.max(10, Math.round(metres / 10) * 10)} m` : `± ${Math.round(metres / 1000)} km`;
}
