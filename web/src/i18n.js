import chinese from "./zh-CN.json";

const preferenceKey = "csmpa-language";
const requested = new URLSearchParams(location.search).get("lang");
let saved;
try {
  saved = localStorage.getItem(preferenceKey);
} catch {}

export const locale =
  (requested === null ? saved : requested) === "zh-CN" ? "zh-CN" : "en-US";
export const isChinese = locale === "zh-CN";

export function t(message, values = {}) {
  const translated =
    isChinese && Object.hasOwn(chinese, message) ? chinese[message] : message;
  return translated.replace(/\{(\w+)\}/g, (token, key) =>
    Object.hasOwn(values, key) ? String(values[key]) : token,
  );
}

export function viewLink(view, values = {}) {
  const params = new URLSearchParams();
  if (view !== "upcoming") params.set("view", view);
  for (const [key, value] of Object.entries(values)) params.set(key, value);
  if (requested !== null) params.set("lang", isChinese ? "zh-CN" : "en");
  return params.size ? "?" + params : "./";
}

export function switchLanguage() {
  const next = isChinese ? "en" : "zh-CN";
  const url = new URL(location.href);
  try {
    localStorage.setItem(preferenceKey, next);
    url.searchParams.delete("lang");
  } catch {
    url.searchParams.set("lang", next);
  }
  if (url.href === location.href) location.reload();
  else location.assign(url);
}
