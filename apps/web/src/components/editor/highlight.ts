// Highlight words use the italic serif (Cormorant Garamond Italic). Same list as
// pipeline/original/captions/build_captions.py: brand names and a few key words.
const BRANDS = new Set(["mastercard", "visa", "unionpay", "paypal", "cybersource", "nic", "youtube", "facebook", "instagram"]);
const KEY_LATIN = new Set(["pahilo", "patak", "gateway", "e-commerce"]);

export function isHighlight(word: string, _script: string): boolean {
  const t = word.replace(/^[,?!;:"']+|[,?!;:"']+$/g, "").toLowerCase();
  return BRANDS.has(t) || KEY_LATIN.has(t);
}
